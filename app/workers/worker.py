from arq.connections import RedisSettings

from app.config import ARQ_REDIS_HOST, ARQ_REDIS_PASSWORD, ARQ_REDIS_PORT, ARQ_REDIS_DATABASE
from app.workers.image_jobs import run_image_job


class WorkerSettings:
    functions = [run_image_job]
    redis_settings = RedisSettings(
        host=ARQ_REDIS_HOST,
        port=ARQ_REDIS_PORT,
        password=ARQ_REDIS_PASSWORD,
        database=ARQ_REDIS_DATABASE,
    )
