# Imbi MCP Python Server

A FastMCP-based Python Model Context Protocol (MCP) server for interacting with the Imbi project management API.

## Usage
### With Claude Code

Add this to your Claude Code MCP server configuration:

```json
{
  "imbi": {
    "type": "stdio",
    "command": "uv",
    "environment": {
      "UV_PROJECT_ENVIRONMENT": "<path you cloned this repo to>"
    },
    "args": [
      "run",
      "imbi-mcp",
      "--url", "https://your-imbi-instance.com",
      "--api-token", "your-access-token"
    ]
  }
}
```
