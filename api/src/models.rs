use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum JobStatus {
    Queued,
    Ingesting,
    SeparatingAudio,
    Transcribing,
    Translating,
    ReadyForReview,
    Synthesizing,
    Mixing,
    Completed,
    Failed,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SpeakerProfile {
    pub id: String,
    pub label: String,
    pub reference_audio_url: Option<String>,
    pub reference_text: Option<String>,
    pub total_duration_sec: f64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct TranscriptSegment {
    pub id: usize,
    pub start: f64,
    pub end: f64,
    pub speaker_id: String,
    pub original_text: String,
    pub translated_text: String,
    pub speed_ratio: Option<f64>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct DubbingJob {
    pub id: String,
    pub status: JobStatus,
    pub progress: u8,
    pub current_step: String,
    pub source_type: String,
    pub source_url: Option<String>,
    pub source_lang: String,
    pub target_lang: String,
    pub translation_provider: String,
    pub auto_render: bool,
    pub speakers: Vec<SpeakerProfile>,
    pub segments: Vec<TranscriptSegment>,
    pub original_video_url: Option<String>,
    pub dubbed_video_url: Option<String>,
    pub subtitle_srt_url: Option<String>,
    pub error: Option<String>,
    pub created_at: DateTime<Utc>,
    pub updated_at: DateTime<Utc>,
}

#[derive(Debug, Deserialize)]
pub struct UpdateSegmentsRequest {
    pub speakers: Option<Vec<SpeakerProfile>>,
    pub segments: Vec<TranscriptSegment>,
}

#[derive(Debug, Serialize)]
pub struct WorkerAnalyzeRequest {
    pub job_id: String,
    pub source_url: Option<String>,
    pub video_path: Option<String>,
    pub subtitle_path: Option<String>,
    pub source_lang: String,
    pub target_lang: String,
    pub translation_provider: String,
}

#[derive(Debug, Deserialize)]
pub struct WorkerAnalyzeResponse {
    pub speakers: Vec<SpeakerProfile>,
    pub segments: Vec<TranscriptSegment>,
    pub original_video_rel: String,
}

#[derive(Debug, Serialize)]
pub struct WorkerSynthesizeRequest {
    pub job_id: String,
    pub target_lang: String,
    pub speakers: Vec<SpeakerProfile>,
    pub segments: Vec<TranscriptSegment>,
}

#[derive(Debug, Deserialize)]
pub struct WorkerSynthesizeResponse {
    pub dubbed_video_rel: String,
    pub subtitle_srt_rel: String,
    pub segments: Vec<TranscriptSegment>,
}
