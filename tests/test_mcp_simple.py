"""简单测试MCP新功能模块"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 测试导入
print('测试导入...')
try:
    from tools.schemas import ToolSchema, ToolResult
    print('  schemas 导入成功')
except Exception as e:
    print(f'  schemas 导入失败: {e}')

try:
    from tools.circuit_breaker import CircuitBreaker, CircuitBreakerConfig
    print('  circuit_breaker 导入成功')
except Exception as e:
    print(f'  circuit_breaker 导入失败: {e}')

try:
    from tools.cache import ToolResultCache
    print('  cache 导入成功')
except Exception as e:
    print(f'  cache 导入失败: {e}')

try:
    from tools.source_handler import SourceHandlerRegistry, MCPSourceHandler
    print('  source_handler 导入成功')
except Exception as e:
    print(f'  source_handler 导入失败: {e}')

try:
    from tools.mcp_client import MCPToolClient, MCPHealthStatus
    print('  mcp_client 导入成功')
except Exception as e:
    print(f'  mcp_client 导入失败: {e}')

try:
    from tools.connection_manager import MCPConnectionManager
    print('  connection_manager 导入成功')
except Exception as e:
    print(f'  connection_manager 导入失败: {e}')

# 测试健康检查
print('\n测试健康检查...')
try:
    status = MCPHealthStatus()
    print(f'  初始状态: is_healthy={status.is_healthy}')
    status.record_failure()
    status.record_failure()
    status.record_failure()
    print(f'  3次失败后: is_healthy={status.is_healthy}')
    assert not status.is_healthy
    status.record_success()
    print(f'  成功后: is_healthy={status.is_healthy}')
    assert status.is_healthy
    print('  健康检查测试通过')
except Exception as e:
    print(f'  健康检查测试失败: {e}')

# 测试熔断器
print('\n测试熔断器...')
try:
    config = CircuitBreakerConfig(failure_threshold=3, reset_timeout=0.5)
    breaker = CircuitBreaker('test', config)
    print(f'  初始状态: {breaker.state}')
    for i in range(3):
        breaker._on_failure()
    print(f'  3次失败后: {breaker.state}')
    assert breaker.state.value == 'open'
    print('  熔断器测试通过')
except Exception as e:
    print(f'  熔断器测试失败: {e}')

# 测试缓存
print('\n测试缓存...')
try:
    cache = ToolResultCache(ttl_seconds=0.5, max_size=10)
    cache.set('tool1', {'arg': 'value'}, 'result1')
    cached = cache.get('tool1', {'arg': 'value'})
    print(f'  缓存命中: {cached}')
    assert cached == 'result1'
    import time
    time.sleep(0.6)
    expired = cache.get('tool1', {'arg': 'value'})
    print(f'  缓存过期: {expired}')
    assert expired is None
    print('  缓存测试通过')
except Exception as e:
    print(f'  缓存测试失败: {e}')

# 测试源处理器
print('\n测试源处理器...')
try:
    registry = SourceHandlerRegistry()
    handler = MCPSourceHandler()
    registry.register('mcp', handler)
    sources = registry.get_registered_sources()
    print(f'  已注册源: {sources}')
    assert 'mcp' in sources
    print('  源处理器测试通过')
except Exception as e:
    print(f'  源处理器测试失败: {e}')

print('\n所有测试完成!')
