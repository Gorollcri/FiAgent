"""检查配置"""
import sys
sys.path.insert(0, '.')

from config import Settings

settings = Settings.from_env()
print('MCP Enabled:', settings.mcp_enabled)
print('MCP Server Name:', settings.mcp_server_name)
print('MCP Server Command:', settings.mcp_server_command)
print('MCP Server Args:', settings.mcp_server_args)
print('Tool Timeout:', settings.tool_timeout_seconds)
