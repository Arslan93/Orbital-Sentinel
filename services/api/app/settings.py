"""Validated deployment configuration, read once at API startup."""

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    seed: int = 2402
    object_count: int = 10
    time_scale: float = 30.0
    cors_origins: tuple[str, ...] = ("http://localhost:3000", "http://127.0.0.1:3000")
    evaluation_enabled: bool = True
    log_level: str = "info"
    demo_control_token: str = ""
    api_replica_count: int = 1

    @classmethod
    def from_env(cls) -> "Settings":
        origins = tuple(item.strip().rstrip("/") for item in
                        os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
                        if item.strip())
        settings = cls(
            seed=int(os.getenv("SCENARIO_SEED", "2402")),
            object_count=int(os.getenv("SCENARIO_OBJECT_COUNT", "10")),
            time_scale=float(os.getenv("SCENARIO_TIME_SCALE", "30")),
            cors_origins=origins,
            evaluation_enabled=os.getenv("ENABLE_EVALUATION_MODE", os.getenv("EVALUATION_MODE", "true")).lower() in {"1", "true", "yes"},
            log_level=os.getenv("LOG_LEVEL", "info").lower(),
            demo_control_token=os.getenv("DEMO_CONTROL_TOKEN", ""),
            api_replica_count=int(os.getenv("API_REPLICA_COUNT", "1")),
        )
        if settings.object_count not in (10, 50):
            raise ValueError("SCENARIO_OBJECT_COUNT must be 10 or 50")
        if not 0 < settings.time_scale <= 300:
            raise ValueError("SCENARIO_TIME_SCALE must be in (0, 300]")
        if not origins or any(not item.startswith(("http://", "https://")) for item in origins):
            raise ValueError("CORS_ORIGINS must contain explicit http(s) origins")
        if settings.log_level not in {"critical", "error", "warning", "info", "debug"}:
            raise ValueError("LOG_LEVEL is invalid")
        if settings.api_replica_count != 1:
            raise ValueError("API_REPLICA_COUNT must be 1 while scenario state is in memory")
        if settings.demo_control_token and (len(settings.demo_control_token) < 32 or settings.demo_control_token.startswith("replace-")):
            raise ValueError("DEMO_CONTROL_TOKEN must be a non-placeholder value of at least 32 characters")
        return settings
