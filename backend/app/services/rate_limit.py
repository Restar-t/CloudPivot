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
tokens = math.min(burst, math.max(tokens, -burst) + (now - ts) / 1000.0 * rate)
local allowed = 0
local wait_ms = 0
if tokens >= size then
  tokens = tokens - size
  allowed = 1
else
  wait_ms = math.ceil((size - tokens) / rate * 1000)
end
redis.call('HSET', key, 'tokens', tokens, 'ts', now)
redis.call('EXPIRE', key, 86400)
return {allowed, wait_ms}
"""


async def consume_bytes(redis: Redis, scope_key: str, size: int) -> tuple[bool, int]:
    """预扣 size 字节额度。返回 (是否放行, 建议等待秒数)。

    语义口径：请求级“下载额度控制”——进入时按预期字节数预扣，额度不足即 429
    （Retry-After 给出补足额度的时间）；**放行后的传输速率不做持续节流**。
    """
    settings = get_settings()
    if not settings.rate_limit_enabled:
        return True, 0
    burst = max(settings.download_rate_burst_bytes, 1)
    now_ms = int(__import__("time").time() * 1000)
    result = await redis.eval(
        _LUA, 1, f"rl:{scope_key}",
        now_ms, settings.download_rate_limit_bytes, burst, size,
    )
    allowed = int(result[0]) == 1
    retry_after = max(1, int(result[1]) / 1000) if not allowed else 0
    return allowed, retry_after
