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
    "env": {
      "IMBI_API_TOKEN": "your-access-token",
      "IMBI_URL": "https://your-imbi-instance.com",
      "UV_PROJECT": "<path you cloned this repo to>"
    },
    "args": ["run", "imbi-mcp"]
  }
}
```
