use std::env;
use std::path::PathBuf;

#[derive(Clone, Debug)]
pub struct AppConfig {
    pub port: u16,
    pub media_dir: PathBuf,
    pub sqlite_path: PathBuf,
    pub worker_url: String,
    pub redis_url: Option<String>,
    pub default_translation_provider: String,
}

impl AppConfig {
    pub fn from_env() -> Self {
        let media_dir = PathBuf::from(
            env::var("MEDIA_DIR").unwrap_or_else(|_| "/data/media".to_string()),
        );
        let sqlite_path = env::var("SQLITE_PATH")
            .ok()
            .filter(|s| !s.trim().is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(|| media_dir.join("ngom.db"));
        Self {
            port: env::var("PORT")
                .ok()
                .and_then(|v| v.parse().ok())
                .unwrap_or(8080),
            media_dir,
            sqlite_path,
            worker_url: env::var("WORKER_URL")
                .unwrap_or_else(|_| "http://localhost:8000".to_string()),
            redis_url: env::var("REDIS_URL").ok().filter(|s| !s.trim().is_empty()),
            default_translation_provider: env::var("TRANSLATION_PROVIDER")
                .unwrap_or_else(|_| "local".to_string()),
        }
    }
}
