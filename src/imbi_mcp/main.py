"""Main entry point for the Imbi MCP server."""

import asyncio
import os
import sys
from typing import Optional

from .server import create_server


async def main():
    """Main async entry point for the MCP server."""
    # Get configuration from environment variables or command line args
    base_url = os.getenv("IMBI_URL", "")
    api_token = os.getenv("IMBI_API_TOKEN", "")
    parallel_limit = int(os.getenv("IMBI_PARALLEL_LIMIT", "50"))

    # Validate required configuration
    if not base_url:
        print("Error: URL is required. Set via IMBI_URL environment variable.", file=sys.stderr)
        sys.exit(1)

    if not api_token:
        print("Error: API token is required. Set via IMBI_API_TOKEN environment variable.", file=sys.stderr)
        sys.exit(1)

    # Create and run the server
    server = create_server(base_url, api_token, parallel_limit)

    try:
        await server.run()
    except KeyboardInterrupt:
        print("\nShutting down...", file=sys.stderr)
    except Exception as e:
        print(f"MCP server error: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        await server.cleanup()


def main_sync():
    """Synchronous entry point that runs the async main function."""
    # Get configuration from environment variables
    base_url = os.getenv("IMBI_URL", "")
    api_token = os.getenv("IMBI_API_TOKEN", "")
    parallel_limit = int(os.getenv("IMBI_PARALLEL_LIMIT", "50"))

    # Validate required configuration
    if not base_url:
        print("Error: URL is required. Set via IMBI_URL environment variable.", file=sys.stderr)
        sys.exit(1)

    if not api_token:
        print("Error: API token is required. Set via IMBI_API_TOKEN environment variable.", file=sys.stderr)
        sys.exit(1)

    # Create the server and let FastMCP handle the event loop
    server = create_server(base_url, api_token, parallel_limit)
    server.setup_tools()
    server.mcp.run()


if __name__ == "__main__":
    main_sync()