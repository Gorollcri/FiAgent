"""测试asyncio修复 - 完整测试"""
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
print(f"初始健康状态: is_healthy={client.is_healthy()}")

print("\n测试健康检查...")
result = client.check_health(timeout_seconds=30)
print(f"健康检查结果: {result}")
print(f"健康状态: is_healthy={client.is_healthy()}")

print("\n测试list_tools...")
try:
    tools = client.list_tools(timeout_seconds=30)
    print(f"发现工具数量: {len(tools)}")
    for tool in tools:
        print(f"  - {tool.name}")
except Exception as e:
    print(f"list_tools异常: {type(e).__name__}: {e}")

print("\n测试完成!")
