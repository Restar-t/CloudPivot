"""用户级字节令牌桶限速（M8.3）：Redis Lua 原子执行，跨 uvicorn 进程一致。

- 作用面：下载/预览/ZIP 与公开分享下载/预览路由（数据面）；
- 成员按 user_id 聚合；公开分享按会话 token 聚合；
- 开关/速率/桶容量配置化；关闭（默认测试环境）时零开销直通。
"""
import logging

from redis.asyncio import Redis

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# KEYS[1]=key ARGV: now_ms, rate(bytes/s), burst(bytes), size(bytes)
_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local rate = tonumber(ARGV[2])
local burst = tonumber(ARGV[3])
local size = tonumber(ARGV[4])
local t = redis.call('HMGET', key, 'tokens', 'ts')
local tokens = tonumber(t[1]) or burst
local ts = tonumber(t[2]) or now
if ts > now then ts = now end
tokens = math.min(burst, tokens + (now - ts) / 1000.0 * rate)
local allowed = 0
if tokens >= size then tokens = tokens - size; allowed = 1 end
redis.call('HSET', key, 'tokens', tokens, 'ts', now)
redis.call('EXPIRE', key, 86400)
return allowed
"""


async def consume_bytes(redis: Redis, scope_key: str, size: int) -> bool:
    """预扣 size 字节令牌；不足 → False（调用方转 429）。size 超过桶容量时按整桶扣。"""
    settings = get_settings()
    if not settings.rate_limit_enabled:
        return True
    burst = max(settings.download_rate_burst_bytes, 1)
    need = min(size, burst)
    now_ms = int(__import__("time").time() * 1000)
    allowed = await redis.eval(
        _LUA, 1, f"rl:{scope_key}",
        now_ms, settings.download_rate_limit_bytes, burst, need,
    )
    return int(allowed) == 1
