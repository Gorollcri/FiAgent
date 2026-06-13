"""测试asyncio修复 - 直接调用"""
import sys
sys.path.insert(0, '.')

from tools.mcp_client import MCPToolClient, MCPHealthStatus

print("创建MCPToolClient...")
client = MCPToolClient(
    server_name="local_demo",
    command=r"D:\anaconda3\envs\TestCaseAgent\python.exe",
    args=["-m", "tools.mcp_server"],
)

# 重置健康状态
client.health_status = MCPHealthStatus()
print(f"健康状态已重置: is_healthy={client.is_healthy()}")

print("\n直接测试list_tools（跳过健康检查）...")
try:
    # 临时禁用健康检查
    client.health_check_interval = 999999
    tools = client.list_tools(timeout_seconds=30)
    print(f"发现工具数量: {len(tools)}")
    for tool in tools:
        print(f"  - {tool.name}")
except Exception as e:
    print(f"list_tools异常: {type(e).__name__}: {e}")
    import traceback
    traceback.print_exc()

print("\n测试完成!")
