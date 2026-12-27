use std::collections::HashMap;
use std::path::Path;
use std::sync::Arc;

use chrono::Utc;
use tokio::fs;
use tokio::sync::{broadcast, RwLock};
use tracing::{error, info, warn};

use crate::config::AppConfig;
use crate::models::{
    DubbingJob, JobStatus, WorkerAnalyzeRequest, WorkerAnalyzeResponse, WorkerSynthesizeRequest,
    WorkerSynthesizeResponse,
};

#[derive(Clone)]
pub struct AppState {
    pub config: AppConfig,
    pub jobs: Arc<RwLock<HashMap<String, DubbingJob>>>,
    pub http: reqwest::Client,
    pub events_tx: broadcast::Sender<DubbingJob>,
}

impl AppState {
    pub async fn new(config: AppConfig) -> Self {
        let jobs = Self::load_jobs_from_disk(&config.media_dir).await;
        info!("Loaded {} existing dubbing job(s) from disk", jobs.len());
        let (events_tx, _) = broadcast::channel(128);
        Self {
            config,
            jobs: Arc::new(RwLock::new(jobs)),
            http: reqwest::Client::new(),
            events_tx,
        }
    }

    async fn load_jobs_from_disk(media_dir: &Path) -> HashMap<String, DubbingJob> {
        let mut map = HashMap::new();
        let Ok(mut entries) = fs::read_dir(media_dir).await else {
            return map;
        };
        while let Ok(Some(entry)) = entries.next_entry().await {
            let job_file = entry.path().join("job.json");
            if let Ok(content) = fs::read_to_string(&job_file).await {
                match serde_json::from_str::<DubbingJob>(&content) {
                    Ok(job) => {
                        map.insert(job.id.clone(), job);
                    }
                    Err(e) => {
                        warn!("Ignoring invalid job file {:?}: {}", job_file, e);
                    }
                }
            }
        }
        map
    }

    pub async fn persist_job(&self, job: &DubbingJob) {
        let job_dir = self.config.media_dir.join(&job.id);
        if let Err(e) = fs::create_dir_all(&job_dir).await {
            warn!("Failed to create job dir {:?}: {}", job_dir, e);
            return;
        }
        let job_file = job_dir.join("job.json");
        if let Ok(json) = serde_json::to_string_pretty(job) {
            if let Err(e) = fs::write(&job_file, json).await {
                warn!("Failed to persist {:?}: {}", job_file, e);
            }
        }
    }

    pub async fn insert_job(&self, job: DubbingJob) {
        self.persist_job(&job).await;
        let mut jobs = self.jobs.write().await;
        jobs.insert(job.id.clone(), job.clone());
        let _ = self.events_tx.send(job);
    }

    pub async fn update_job<F>(&self, job_id: &str, f: F)
    where
        F: FnOnce(&mut DubbingJob),
    {
        let updated = {
            let mut jobs = self.jobs.write().await;
            if let Some(job) = jobs.get_mut(job_id) {
                f(job);
                job.updated_at = Utc::now();
                Some(job.clone())
            } else {
                None
            }
        };
        if let Some(job) = updated {
            self.persist_job(&job).await;
            let _ = self.events_tx.send(job);
        }
    }
}

pub async fn run_analyze_pipeline(
    state: AppState,
    job_id: String,
    req: WorkerAnalyzeRequest,
    auto_render: bool,
) {
    state
        .update_job(&job_id, |job| {
            job.status = JobStatus::Ingesting;
            job.progress = 15;
            job.current_step =
                "Extraction vidéo/audio, séparation Demucs et transcription...".to_string();
        })
        .await;

    let analyze_url = format!("{}/analyze", state.config.worker_url);
    info!("Dispatching analyze request for job {} to {}", job_id, analyze_url);

    let res = state.http.post(&analyze_url).json(&req).send().await;

    match res {
        Ok(resp) if resp.status().is_success() => {
            match resp.json::<WorkerAnalyzeResponse>().await {
                Ok(data) => {
                    let speakers = data.speakers.clone();
                    let segments = data.segments.clone();
                    let (target_lang, tts_engine, kokoro_voice, max_speedup_ratio, ducking_db) = {
                        let jobs = state.jobs.read().await;
                        jobs.get(&job_id)
                            .map(|j| {
                                (
                                    j.target_lang.clone(),
                                    j.tts_engine.clone(),
                                    j.kokoro_voice.clone(),
                                    j.max_speedup_ratio,
                                    j.ducking_db,
                                )
                            })
                            .unwrap_or_else(|| ("fr".to_string(), None, None, None, None))
                    };

                    state
                        .update_job(&job_id, |job| {
                            job.speakers = data.speakers;
                            job.segments = data.segments;
                            job.original_video_url =
                                Some(format!("/api/jobs/{}/media/{}", job_id, data.original_video_rel));
                            job.status = JobStatus::ReadyForReview;
                            job.progress = 60;
                            job.current_step =
                                "Analyse terminée. Prêt pour validation ou rendu final.".to_string();
                        })
                        .await;

                    if auto_render {
                        let synth_req = WorkerSynthesizeRequest {
                            job_id: job_id.clone(),
                            target_lang,
                            speakers,
                            segments,
                            tts_engine,
                            kokoro_voice,
                            max_speedup_ratio,
                            ducking_db,
                        };
                        run_synthesize_pipeline(state, job_id, synth_req).await;
                    }
                }
                Err(e) => {
                    error!("Failed to parse worker analyze response: {}", e);
                    state
                        .update_job(&job_id, |job| {
                            job.status = JobStatus::Failed;
                            job.error = Some(format!("Erreur de décodage worker: {}", e));
                        })
                        .await;
                }
            }
        }
        Ok(resp) => {
            let status = resp.status();
            let body = resp.text().await.unwrap_or_default();
            error!("Worker analyze returned {}: {}", status, body);
            state
                .update_job(&job_id, |job| {
                    job.status = JobStatus::Failed;
                    job.error = Some(format!("Erreur worker ({}): {}", status, body));
                })
                .await;
        }
        Err(e) => {
            error!("Failed to reach worker: {}", e);
            state
                .update_job(&job_id, |job| {
                    job.status = JobStatus::Failed;
                    job.error = Some(format!("Worker IA inaccessible: {}", e));
                })
                .await;
        }
    }
}

pub async fn run_synthesize_pipeline(
    state: AppState,
    job_id: String,
    req: WorkerSynthesizeRequest,
) {
    state
        .update_job(&job_id, |job| {
            job.status = JobStatus::Synthesizing;
            job.progress = 75;
            job.current_step = "Clonage vocal NeuTTS et mixage audio/vidéo...".to_string();
        })
        .await;

    let synth_url = format!("{}/synthesize", state.config.worker_url);
    info!("Dispatching synthesize request for job {} to {}", job_id, synth_url);

    let res = state.http.post(&synth_url).json(&req).send().await;

    match res {
        Ok(resp) if resp.status().is_success() => {
            match resp.json::<WorkerSynthesizeResponse>().await {
                Ok(data) => {
                    state
                        .update_job(&job_id, |job| {
                            job.segments = data.segments;
                            job.dubbed_video_url =
                                Some(format!("/api/jobs/{}/media/{}", job_id, data.dubbed_video_rel));
                            job.audio_wav_url =
                                Some(format!("/api/jobs/{}/media/{}", job_id, data.audio_wav_rel));
                            job.subtitle_srt_url =
                                Some(format!("/api/jobs/{}/media/{}", job_id, data.subtitle_srt_rel));
                            job.status = JobStatus::Completed;
                            job.progress = 100;
                            job.current_step = "Doublage vidéo terminé !".to_string();
                        })
                        .await;
                }
                Err(e) => {
                    error!("Failed to parse worker synthesize response: {}", e);
                    state
                        .update_job(&job_id, |job| {
                            job.status = JobStatus::Failed;
                            job.error = Some(format!("Erreur de décodage rendu: {}", e));
                        })
                        .await;
                }
            }
        }
        Ok(resp) => {
            let status = resp.status();
            let body = resp.text().await.unwrap_or_default();
            error!("Worker synthesize returned {}: {}", status, body);
            state
                .update_job(&job_id, |job| {
                    job.status = JobStatus::Failed;
                    job.error = Some(format!("Erreur rendu ({}): {}", status, body));
                })
                .await;
        }
        Err(e) => {
            error!("Failed to reach worker for synthesize: {}", e);
            state
                .update_job(&job_id, |job| {
                    job.status = JobStatus::Failed;
                    job.error = Some(format!("Worker IA inaccessible: {}", e));
                })
                .await;
        }
    }
}
