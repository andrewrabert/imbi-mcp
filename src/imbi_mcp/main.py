#!/usr/bin/env python3
"""Main entry point for the Imbi MCP Python server using FastMCP."""

import argparse
import asyncio
import os
import sys

from .server import mcp, setup_imbi_client


def parse_args() -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        prog="imbi-mcp",
        description="MCP server for interacting with Imbi project management API"
    )

    parser.add_argument(
        "--url",
        required=not bool(os.environ.get("IMBI_URL")),
        default=os.environ.get("IMBI_URL"),
        help="Imbi base URL (can be set via IMBI_URL environment variable)"
    )

    parser.add_argument(
        "--api-token",
        required=not bool(os.environ.get("IMBI_API_TOKEN")),
        default=os.environ.get("IMBI_API_TOKEN"),
        help="Imbi API token for authentication (can be set via IMBI_API_TOKEN environment variable)"
    )

    parser.add_argument(
        "--parallel-limit",
        type=int,
        default=int(os.environ.get("IMBI_PARALLEL_LIMIT", "50")),
        help="Maximum number of parallel requests (default: 50, can be set via IMBI_PARALLEL_LIMIT environment variable)"
    )

    parser.add_argument(
        "--version",
        action="version",
        version="%(prog)s 0.1.0"
    )

    return parser.parse_args()


async def main() -> None:
    """Main entry point."""
    args = parse_args()

    # Validate required configuration
    if not args.url:
        print("Error: URL is required. Set via --url argument or IMBI_URL environment variable.", file=sys.stderr)
        sys.exit(1)

    if not args.api_token:
        print("Error: API token is required. Set via --api-token argument or IMBI_API_TOKEN environment variable.", file=sys.stderr)
        sys.exit(1)

    try:
        # Setup the Imbi client with configuration
        setup_imbi_client(
            base_url=args.url,
            api_token=args.api_token,
            parallel_limit=args.parallel_limit
        )

        # Run the FastMCP server
        await mcp.run()
    except Exception as e:
        print(f"MCP server error: {e}", file=sys.stderr)
        sys.exit(1)


def main_sync() -> None:
    """CLI entry point for setuptools."""
    asyncio.run(main())


if __name__ == "__main__":
    main_sync()