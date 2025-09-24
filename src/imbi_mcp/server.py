"""
Imbi MCP Server using FastMCP and async httpx
"""

import asyncio
from typing import Any, Dict, List, Optional, Union
from urllib.parse import urljoin

import httpx
from async_executor import AsyncExecutor
from mcp.server.fastmcp import FastMCP


# Global state for the server
class ImbiClient:
    def __init__(self, base_url: str, api_token: str, parallel_limit: int = 50):
        self.base_url = base_url.rstrip("/")

        # Initialize async executor for concurrency limiting
        self.executor = AsyncExecutor(max_concurrent=parallel_limit)

        # Configure httpx client with connection pooling
        limits = httpx.Limits(
            max_keepalive_connections=max(10, parallel_limit // 2),
            max_connections=parallel_limit,
        )
        timeout = httpx.Timeout(30.0)

        self.client = httpx.AsyncClient(
            limits=limits,
            timeout=timeout,
            headers={
                "Authorization": f"Bearer {api_token}",
                "Content-Type": "application/json",
                "User-Agent": "imbi-mcp-python/0.1.0",
            },
        )

    async def get(self, endpoint: str, params: Optional[Dict[str, Any]] = None) -> Any:
        """Make a GET request to the Imbi API."""
        url = urljoin(f"{self.base_url}/", endpoint.lstrip("/"))

        response = await self.client.get(url, params=params)
        response.raise_for_status()

        return response.json()

    async def post(self, endpoint: str, data: Dict[str, Any]) -> Any:
        """Make a POST request to the Imbi API."""
        url = urljoin(f"{self.base_url}/", endpoint.lstrip("/"))

        response = await self.client.post(url, json=data)
        response.raise_for_status()

        return response.json()

    async def close(self):
        """Close the HTTP client."""
        await self.client.aclose()

    async def execute_parallel(self, tasks_with_labels: List[tuple]) -> Dict[str, Any]:
        """Execute tasks in parallel using the async executor."""
        # Submit all tasks to the executor
        for endpoint, params, label in tasks_with_labels:
            self.executor.submit(self.get, endpoint, params)

        # Collect results as they complete
        results = []
        async for task in self.executor:
            try:
                result = await task
                results.append(result)
            except Exception as e:
                results.append(e)

        # Return results organized by label
        return {label: result for (_, _, label), result in zip(tasks_with_labels, results)}


# Initialize the FastMCP server
mcp = FastMCP("Imbi MCP Server")

# Initialize the Imbi client (will be configured at startup)
imbi_client: Optional[ImbiClient] = None


def get_imbi_client() -> ImbiClient:
    """Get the configured Imbi client."""
    if imbi_client is None:
        raise RuntimeError(
            "Imbi client not initialized. Call setup_imbi_client() first."
        )
    return imbi_client


def setup_imbi_client(base_url: str, api_token: str, parallel_limit: int = 50) -> None:
    """Setup the global Imbi client."""
    global imbi_client
    imbi_client = ImbiClient(base_url, api_token, parallel_limit)


@mcp.tool()
async def list_namespaces() -> List[Dict[str, Any]]:
    """List all namespaces in Imbi"""
    client = get_imbi_client()
    return await client.get("/namespaces")


@mcp.tool()
async def create_namespace(
    name: str, description: Optional[str] = None, icon_class: Optional[str] = None
) -> Dict[str, Any]:
    """Create a new namespace in Imbi"""
    client = get_imbi_client()
    payload = {"name": name}
    if description:
        payload["description"] = description
    if icon_class:
        payload["icon_class"] = icon_class
    return await client.post("/namespaces", payload)


@mcp.tool()
async def list_components(
    limit: Optional[int] = None, token: Optional[str] = None
) -> Dict[str, Any]:
    """List components in Imbi with optional pagination"""
    client = get_imbi_client()
    params = {}
    if limit:
        params["limit"] = limit
    if token:
        params["token"] = token
    return await client.get("/components", params=params if params else None)


@mcp.tool()
async def list_environments() -> List[Dict[str, Any]]:
    """List all environments in Imbi"""
    client = get_imbi_client()
    return await client.get("/environments")


@mcp.tool()
async def create_environment(
    name: str, description: Optional[str] = None, icon_class: Optional[str] = None
) -> Dict[str, Any]:
    """Create a new environment in Imbi"""
    client = get_imbi_client()
    payload = {"name": name}
    if description:
        payload["description"] = description
    if icon_class:
        payload["icon_class"] = icon_class
    return await client.post("/environments", payload)


@mcp.tool()
async def get_activity_feed(
    limit: Optional[int] = None, since: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Get the activity feed from Imbi with optional filters and pagination"""
    client = get_imbi_client()
    params = {}
    if limit:
        params["limit"] = limit
    if since:
        params["since"] = since
    return await client.get("/activity", params=params if params else None)


@mcp.tool()
async def list_projects(
    namespace_id: Optional[int] = None,
    limit: Optional[int] = None,
    token: Optional[str] = None,
) -> Dict[str, Any]:
    """List projects in Imbi with optional filters and pagination"""
    client = get_imbi_client()
    params = {}
    if namespace_id:
        params["namespace_id"] = namespace_id
    if limit:
        params["limit"] = limit
    if token:
        params["token"] = token
    return await client.get("/projects", params=params if params else None)


@mcp.tool()
async def list_project_types() -> List[Dict[str, Any]]:
    """List all project types in Imbi"""
    client = get_imbi_client()
    return await client.get("/project-types")


@mcp.tool()
async def list_groups() -> List[Dict[str, Any]]:
    """List all groups in Imbi"""
    client = get_imbi_client()
    return await client.get("/groups")


@mcp.tool()
async def get_status() -> Dict[str, Any]:
    """Get the system status from Imbi"""
    client = get_imbi_client()
    return await client.get("/status")


@mcp.tool()
async def get_project(
    project_ids: List[int],
) -> Union[Dict[str, Any], Dict[str, Dict[str, Any]]]:
    """Get detailed information for one or more projects by ID"""
    client = get_imbi_client()

    if len(project_ids) == 1:
        return await client.get(f"/projects/{project_ids[0]}")
    else:
        # Submit tasks to executor for concurrency limiting
        for pid in project_ids:
            client.executor.submit(client.get, f"/projects/{pid}")

        # Collect results as they complete
        results = []
        async for task in client.executor:
            try:
                result = await task
                results.append(result)
            except Exception as e:
                results.append(e)

        return {str(pid): result for pid, result in zip(project_ids, results)}


@mcp.tool()
async def get_project_facts(project_ids: List[int]) -> Dict[str, Any]:
    """Get project facts for one or more projects by ID"""
    client = get_imbi_client()

    # Submit tasks to executor for concurrency limiting
    for pid in project_ids:
        client.executor.submit(client.get, f"/projects/{pid}/facts")

    # Collect results as they complete
    results = []
    async for task in client.executor:
        try:
            result = await task
            results.append(result)
        except Exception as e:
            results.append(e)

    return {str(pid): result for pid, result in zip(project_ids, results)}


@mcp.tool()
async def get_project_dependencies(project_ids: List[int]) -> Dict[str, Any]:
    """Get project dependencies for one or more projects by ID"""
    client = get_imbi_client()

    # Submit tasks to executor for concurrency limiting
    for pid in project_ids:
        client.executor.submit(client.get, f"/projects/{pid}/dependencies")

    # Collect results as they complete
    results = []
    async for task in client.executor:
        try:
            result = await task
            results.append(result)
        except Exception as e:
            results.append(e)

    return {str(pid): result for pid, result in zip(project_ids, results)}


@mcp.tool()
async def get_project_components(project_ids: List[int]) -> Dict[str, Any]:
    """Get project components for one or more projects by ID"""
    client = get_imbi_client()

    # Submit tasks to executor for concurrency limiting
    for pid in project_ids:
        client.executor.submit(client.get, f"/projects/{pid}/components")

    # Collect results as they complete
    results = []
    async for task in client.executor:
        try:
            result = await task
            results.append(result)
        except Exception as e:
            results.append(e)

    return {str(pid): result for pid, result in zip(project_ids, results)}


@mcp.tool()
async def get_project_urls(project_ids: List[int]) -> Dict[str, Any]:
    """Get project URLs for one or more projects by ID"""
    client = get_imbi_client()

    # Submit tasks to executor for concurrency limiting
    for pid in project_ids:
        client.executor.submit(client.get, f"/projects/{pid}/urls")

    # Collect results as they complete
    results = []
    async for task in client.executor:
        try:
            result = await task
            results.append(result)
        except Exception as e:
            results.append(e)

    return {str(pid): result for pid, result in zip(project_ids, results)}


@mcp.tool()
async def get_project_notes(project_ids: List[int]) -> Dict[str, Any]:
    """Get project notes for one or more projects by ID"""
    client = get_imbi_client()

    # Submit tasks to executor for concurrency limiting
    for pid in project_ids:
        client.executor.submit(client.get, f"/projects/{pid}/notes")

    # Collect results as they complete
    results = []
    async for task in client.executor:
        try:
            result = await task
            results.append(result)
        except Exception as e:
            results.append(e)

    return {str(pid): result for pid, result in zip(project_ids, results)}


@mcp.tool()
async def get_project_links(project_ids: List[int]) -> Dict[str, Any]:
    """Get project links for one or more projects by ID"""
    client = get_imbi_client()

    # Submit tasks to executor for concurrency limiting
    for pid in project_ids:
        client.executor.submit(client.get, f"/projects/{pid}/links")

    # Collect results as they complete
    results = []
    async for task in client.executor:
        try:
            result = await task
            results.append(result)
        except Exception as e:
            results.append(e)

    return {str(pid): result for pid, result in zip(project_ids, results)}


@mcp.tool()
async def get_component(package_urls: List[str]) -> Dict[str, Any]:
    """Get component information by one or more package URLs"""
    client = get_imbi_client()

    # Submit tasks to executor for concurrency limiting
    for url in package_urls:
        client.executor.submit(client.get, "/components/by-package-url", params={"package_url": url})

    # Collect results as they complete
    results = []
    async for task in client.executor:
        try:
            result = await task
            results.append(result)
        except Exception as e:
            results.append(e)

    return {url: result for url, result in zip(package_urls, results)}


@mcp.tool()
async def batch_get_projects(
    project_ids: List[int],
    include_facts: bool = True,
    include_dependencies: bool = True,
    include_components: bool = True,
    include_urls: bool = True,
    include_notes: bool = True,
    include_links: bool = True,
) -> Dict[str, Dict[str, Any]]:
    """Efficiently get multiple projects and their related data in a single optimized request"""
    client = get_imbi_client()

    # Prepare all API calls and submit them to the executor
    task_labels = []

    # Basic project info
    for pid in project_ids:
        client.executor.submit(client.get, f"/projects/{pid}")
        task_labels.append(f"project_{pid}")

    # Optional additional data
    if include_facts:
        for pid in project_ids:
            client.executor.submit(client.get, f"/projects/{pid}/facts")
            task_labels.append(f"facts_{pid}")

    if include_dependencies:
        for pid in project_ids:
            client.executor.submit(client.get, f"/projects/{pid}/dependencies")
            task_labels.append(f"dependencies_{pid}")

    if include_components:
        for pid in project_ids:
            client.executor.submit(client.get, f"/projects/{pid}/components")
            task_labels.append(f"components_{pid}")

    if include_urls:
        for pid in project_ids:
            client.executor.submit(client.get, f"/projects/{pid}/urls")
            task_labels.append(f"urls_{pid}")

    if include_notes:
        for pid in project_ids:
            client.executor.submit(client.get, f"/projects/{pid}/notes")
            task_labels.append(f"notes_{pid}")

    if include_links:
        for pid in project_ids:
            client.executor.submit(client.get, f"/projects/{pid}/links")
            task_labels.append(f"links_{pid}")

    # Collect results as they complete
    results = []
    async for task in client.executor:
        try:
            result = await task
            results.append(result)
        except Exception as e:
            results.append(e)

    # Organize results by project
    organized_results = {}
    for pid in project_ids:
        organized_results[str(pid)] = {}

    for label, result in zip(task_labels, results):
        parts = label.split("_", 1)
        data_type = parts[0]
        project_id = parts[1]

        if not isinstance(result, Exception):
            organized_results[project_id][data_type] = result
        else:
            organized_results[project_id][data_type] = {"error": str(result)}

    return organized_results

