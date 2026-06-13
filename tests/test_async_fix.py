"""测试asyncio修复"""
import sys
sys.path.insert(0, '.')

from tools.mcp_client import MCPToolClient

print("创建MCPToolClient...")
client = MCPToolClient(
    server_name="local_demo",
    command=r"D:\anaconda3\envs\TestCaseAgent\python.exe",
    args=["-m", "tools.mcp_server"],
)

print("测试健康检查...")
try:
    result = client.check_health(timeout_seconds=30)
    print(f"健康检查结果: {result}")
except Exception as e:
    print(f"健康检查异常: {e}")

print("测试list_tools...")
try:
    tools = client.list_tools(timeout_seconds=30)
    print(f"发现工具数量: {len(tools)}")
    for tool in tools:
        print(f"  - {tool.name}")
except Exception as e:
    print(f"list_tools异常: {e}")

print("测试完成!")
