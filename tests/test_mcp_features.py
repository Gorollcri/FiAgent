"""测试MCP新功能模块"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import MCPToolClient, CircuitBreaker, ToolResultCache, CircuitBreakerConfig
from time import sleep

def test_health_check():
    """测试健康检查功能"""
    print('=== 测试健康检查 ===')
    client = MCPToolClient(server_name='test', command='echo', args=['hello'])
    print(f'初始健康状态: {client.is_healthy()}')

    # 模拟3次失败
    client.health_status.record_failure()
    client.health_status.record_failure()
    client.health_status.record_failure()
    print(f'3次失败后健康状态: {client.is_healthy()}')
    assert not client.is_healthy(), "3次失败后应该不健康"

    # 恢复
    client.health_status.record_success()
    print(f'恢复后健康状态: {client.is_healthy()}')
    assert client.is_healthy(), "成功后应该恢复健康"
    print('健康检查测试通过!\n')

def test_circuit_breaker():
    """测试熔断器功能"""
    print('=== 测试熔断器 ===')
    config = CircuitBreakerConfig(failure_threshold=3, reset_timeout=1.0)
    breaker = CircuitBreaker('test', config)
    print(f'初始状态: {breaker.state}')

    # 触发熔断
    for i in range(3):
        breaker._on_failure()
    print(f'3次失败后状态: {breaker.state}')
    assert breaker.state.value == 'open', "3次失败后应该熔断"

    # 等待恢复
    sleep(1.1)
    print(f'等待后状态: {breaker.state}')
    # 检查是否可以尝试
    try:
        with breaker.guard():
            print('半开状态允许调用')
    except Exception as e:
        print(f'半开状态调用: {e}')

    print('熔断器测试通过!\n')

def test_cache():
    """测试缓存功能"""
    print('=== 测试缓存 ===')
    cache = ToolResultCache(ttl_seconds=1, max_size=10)

    # 测试缓存设置和获取
    cache.set('tool1', {'arg': 'value'}, 'result1')
    cached = cache.get('tool1', {'arg': 'value'})
    print(f'缓存命中: {cached}')
    assert cached == 'result1', "应该命中缓存"

    # 测试缓存过期
    sleep(1.1)
    expired = cache.get('tool1', {'arg': 'value'})
    print(f'缓存过期后: {expired}')
    assert expired is None, "缓存应该过期"

    # 测试缓存统计
    stats = cache.get_stats()
    print(f'缓存统计: {stats}')
    assert stats['stats']['hits'] == 1, "应该有1次命中"
    assert stats['stats']['misses'] == 1, "应该有1次未命中"

    print('缓存测试通过!\n')

def test_source_handler():
    """测试源处理器注册表"""
    print('=== 测试源处理器注册表 ===')
    from tools.source_handler import SourceHandlerRegistry, MCPSourceHandler

    registry = SourceHandlerRegistry()
    mcp_handler = MCPSourceHandler()

    # 注册处理器
    registry.register('mcp', mcp_handler)
    print(f'已注册源: {registry.get_registered_sources()}')
    assert 'mcp' in registry.get_registered_sources(), "应该注册了mcp源"

    # 获取状态
    status = registry.get_handler_status()
    print(f'处理器状态: {status}')

    print('源处理器注册表测试通过!\n')

if __name__ == '__main__':
    print('开始MCP功能测试...\n')

    try:
        test_health_check()
        test_circuit_breaker()
        test_cache()
        test_source_handler()
        print('所有测试通过!')
    except Exception as e:
        print(f'测试失败: {e}')
        import traceback
        traceback.print_exc()
        sys.exit(1)
