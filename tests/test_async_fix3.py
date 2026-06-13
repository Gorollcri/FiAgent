"""测试asyncio修复 - 直接测试协程"""
import sys
import asyncio
sys.path.insert(0, '.')

from tools.mcp_client import MCPToolClient, MCPHealthStatus, _run_async

print("创建MCPToolClient...")
client = MCPToolClient(
    server_name="local_demo",
    command=r"D:\anaconda3\envs\TestCaseAgent\python.exe",
    args=["-m", "tools.mcp_server"],
)

# 重置健康状态
client.health_status = MCPHealthStatus()
print(f"健康状态已重置: is_healthy={client.is_healthy()}")

print("\n直接测试协程_list_tools...")
try:
    # 直接运行协程
    result = _run_async(client._list_tools(), timeout=30)
    print(f"发现工具数量: {len(result)}")
    for tool in result:
        print(f"  - {tool.name}")
except Exception as e:
    print(f"异常: {type(e).__name__}: {e}")
    import traceback
    traceback.print_exc()

print("\n测试完成!")
