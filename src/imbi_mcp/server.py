"""Imbi MCP server implementation using FastMCP."""

import asyncio
import json
import os
from typing import Any, Dict, List, Optional, Union
from urllib.parse import urljoin

import httpx
from fastmcp import FastMCP


class ImbiMCPServer:
    """MCP server for interacting with Imbi project management API."""

    def __init__(self, base_url: str, api_token: Optional[str] = None, parallel_limit: int = 50):
        """Initialize the Imbi MCP server."""
        self.base_url = base_url.rstrip('/')
        self.api_token = api_token
        self.parallel_limit = parallel_limit

        # Initialize HTTP client with authentication headers
        headers = {'Content-Type': 'application/json'}
        if self.api_token:
            headers['Private-Token'] = self.api_token

        self.client = httpx.AsyncClient(
            headers=headers,
            timeout=httpx.Timeout(60.0)
        )

        # Initialize FastMCP
        self.mcp = FastMCP("imbi-mcp-python")

        # Metadata fields to filter from list_projects (matching Rust implementation)
        self.LIST_PROJECTS_METADATA_FIELDS = {
            "created_by",
            "description",
            "sentry_project_slug",
            "sonarqube_project_key",
            "pagerduty_service_id",
            "last_modified_at",
            "last_modified_by",
            "gitlab_project_id",
            "project_icon",
            "namespace_icon",
            "created_at"
        }

    async def _make_request(self, endpoint: str, method: str = "GET", preserve_pagination: bool = False, **kwargs) -> Union[Dict[str, Any], List[Dict[str, Any]]]:
        """Make an HTTP request to the Imbi API.

        Args:
            endpoint: API endpoint to call
            method: HTTP method to use
            preserve_pagination: If True, return the full response including pagination metadata
            **kwargs: Additional arguments passed to httpx.request
        """
        url = urljoin(f"{self.base_url}/", endpoint.lstrip('/'))

        try:
            response = await self.client.request(method, url, **kwargs)
            response.raise_for_status()
            json_response = response.json()

            # If preserve_pagination is True, always return the full response
            if preserve_pagination:
                return json_response

            # Handle paginated responses that have 'data' field
            if isinstance(json_response, dict) and 'data' in json_response:
                return json_response['data']

            return json_response
        except httpx.HTTPError as e:
            raise Exception(f"HTTP error: {e}")
        except Exception as e:
            raise Exception(f"Request failed: {e}")

    def _filter_projects_fields(self, data: Union[List[Dict[str, Any]], Dict[str, Any]], include_fields: List[str]) -> Union[List[Dict[str, Any]], Dict[str, Any]]:
        """Filter project fields to include only non-metadata fields plus specifically included metadata fields."""
        if isinstance(data, list):
            filtered_data = []
            for item in data:
                if isinstance(item, dict):
                    filtered_item = {
                        k: v for k, v in item.items()
                        if k not in self.LIST_PROJECTS_METADATA_FIELDS or k in include_fields
                    }
                    filtered_data.append(filtered_item)
                else:
                    filtered_data.append(item)
            return filtered_data
        elif isinstance(data, dict):
            return {
                k: v for k, v in data.items()
                if k not in self.LIST_PROJECTS_METADATA_FIELDS or k in include_fields
            }
        return data

    def _exclude_projects_metadata_fields(self, data: Union[List[Dict[str, Any]], Dict[str, Any]]) -> Union[List[Dict[str, Any]], Dict[str, Any]]:
        """Remove all metadata fields from project data."""
        if isinstance(data, list):
            filtered_data = []
            for item in data:
                if isinstance(item, dict):
                    filtered_item = {
                        k: v for k, v in item.items()
                        if k not in self.LIST_PROJECTS_METADATA_FIELDS
                    }
                    filtered_data.append(filtered_item)
                else:
                    filtered_data.append(item)
            return filtered_data
        elif isinstance(data, dict):
            return {
                k: v for k, v in data.items()
                if k not in self.LIST_PROJECTS_METADATA_FIELDS
            }
        return data

    async def _get_project_data_parallel(self, project_ids: List[int], endpoint_suffix: str, data_key: str) -> Dict[str, Any]:
        """Get project data in parallel for multiple projects, like Rust implementation."""
        if not project_ids:
            return {}

        unique_ids = list(set(project_ids))  # Deduplicate
        semaphore = asyncio.Semaphore(self.parallel_limit)

        async def get_single_project_data(project_id: int):
            async with semaphore:
                try:
                    return await self._make_request(f"/projects/{project_id}/{endpoint_suffix}")
                except Exception:
                    return None

        tasks = [get_single_project_data(pid) for pid in unique_ids]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Combine results
        combined = {}
        for i, result in enumerate(results):
            if not isinstance(result, Exception) and result is not None:
                project_id = unique_ids[i]
                combined[str(project_id)] = {data_key: result}

        return combined

    async def get_resources(self) -> List[Dict[str, Any]]:
        """Get all resources exposed by the MCP server, matching Rust implementation."""
        resources = []

        try:
            # Add environments as resources
            try:
                envs = await self._make_request("/environments")
                if isinstance(envs, list):
                    for env in envs:
                        if isinstance(env, dict) and env.get("name"):
                            name = env["name"]
                            resources.append({
                                "uri": f"imbi://environment/{name}",
                                "name": name,
                                "description": env.get("description"),
                                "mimeType": "application/json"
                            })
            except Exception:
                pass  # Continue if environments fail

            # Add namespaces as resources
            try:
                namespaces = await self._make_request("/namespaces")
                if isinstance(namespaces, list):
                    for ns in namespaces:
                        if isinstance(ns, dict) and ns.get("name"):
                            name = ns["name"]
                            resources.append({
                                "uri": f"imbi://namespace/{name}",
                                "name": name,
                                "description": ns.get("description"),
                                "mimeType": "application/json"
                            })
            except Exception:
                pass  # Continue if namespaces fail

            # Add projects as resources (with sub-resources)
            try:
                projects = await self._make_request("/projects")
                if isinstance(projects, list):
                    for project in projects:
                        if isinstance(project, dict) and project.get("name"):
                            name = project["name"]
                            namespace = project.get("namespace", "unknown")

                            # Main project resource
                            resources.append({
                                "uri": f"imbi://project/{namespace}/{name}",
                                "name": f"{namespace}/{name}",
                                "description": project.get("description"),
                                "mimeType": "application/json"
                            })

                            # Project sub-resources
                            sub_resources = [
                                ("facts", "Facts", f"Facts and metadata for project {namespace}/{name}"),
                                ("fact-types", "Fact Types", f"Available fact types for project {namespace}/{name}"),
                                ("fact-history", "Fact History", f"Historical changes to facts for project {namespace}/{name}"),
                                ("dependencies", "Dependencies", f"Dependencies for project {namespace}/{name}"),
                                ("components", "Components", f"Components used by project {namespace}/{name}"),
                                ("urls", "URLs", f"Environment-specific URLs for project {namespace}/{name}"),
                                ("notes", "Notes", f"Documentation and notes for project {namespace}/{name}")
                            ]

                            for resource_type, display_suffix, description in sub_resources:
                                resources.append({
                                    "uri": f"imbi://project/{namespace}/{name}/{resource_type}",
                                    "name": f"{namespace}/{name} {display_suffix}",
                                    "description": description,
                                    "mimeType": "application/json"
                                })

            except Exception:
                pass  # Continue if projects fail

        except Exception:
            pass  # Return empty list if everything fails

        return resources

    async def read_resource(self, uri: str) -> Dict[str, Any]:
        """Read a specific resource by URI, matching Rust implementation."""
        try:
            if uri.startswith("imbi://environment/"):
                env_name = uri[19:]  # Remove "imbi://environment/"
                envs = await self._make_request("/environments")
                if isinstance(envs, list):
                    for env in envs:
                        if isinstance(env, dict) and env.get("name") == env_name:
                            return {
                                "uri": uri,
                                "mimeType": "application/json",
                                "text": json.dumps(env, indent=2)
                            }

            elif uri.startswith("imbi://namespace/"):
                namespace_name = uri[17:]  # Remove "imbi://namespace/"
                namespaces = await self._make_request("/namespaces")
                if isinstance(namespaces, list):
                    for ns in namespaces:
                        if isinstance(ns, dict) and ns.get("name") == namespace_name:
                            return {
                                "uri": uri,
                                "mimeType": "application/json",
                                "text": json.dumps(ns, indent=2)
                            }

            elif uri.startswith("imbi://project/"):
                # Parse project URI: imbi://project/{namespace}/{name}[/{resource_type}]
                path_parts = uri[15:].split("/")  # Remove "imbi://project/"
                if len(path_parts) >= 2:
                    namespace = path_parts[0]
                    project_name = path_parts[1]
                    resource_type = path_parts[2] if len(path_parts) > 2 else None

                    # Find the project
                    projects = await self._make_request("/projects")
                    if isinstance(projects, list):
                        project = None
                        for p in projects:
                            if isinstance(p, dict) and p.get("name") == project_name and p.get("namespace") == namespace:
                                project = p
                                break

                        if project:
                            project_id = project.get("id")
                            if resource_type is None:
                                # Return main project data
                                return {
                                    "uri": uri,
                                    "mimeType": "application/json",
                                    "text": json.dumps(project, indent=2)
                                }
                            elif project_id:
                                # Return specific resource data
                                endpoint_map = {
                                    "facts": f"/projects/{project_id}/facts",
                                    "fact-types": f"/projects/{project_id}/fact-types",
                                    "fact-history": f"/projects/{project_id}/fact-history",
                                    "dependencies": f"/projects/{project_id}/dependencies",
                                    "components": f"/projects/{project_id}/components",
                                    "urls": f"/projects/{project_id}/urls",
                                    "notes": f"/projects/{project_id}/notes"
                                }

                                if resource_type in endpoint_map:
                                    try:
                                        data = await self._make_request(endpoint_map[resource_type])
                                        return {
                                            "uri": uri,
                                            "mimeType": "application/json",
                                            "text": json.dumps(data, indent=2)
                                        }
                                    except Exception:
                                        pass

            # Resource not found
            raise Exception(f"Resource not found: {uri}")

        except Exception as e:
            raise Exception(f"Failed to read resource {uri}: {e}")

    def setup_tools(self):
        """Set up all MCP tools and resources."""

        # Set up resources
        @self.mcp.resource("imbi://")
        async def list_resources() -> List[Dict[str, Any]]:
            """List all available Imbi resources."""
            return await self.get_resources()

        @self.mcp.resource("imbi://environment/{name}")
        async def read_environment_resource(name: str) -> Dict[str, Any]:
            """Read an environment resource."""
            return await self.read_resource(f"imbi://environment/{name}")

        @self.mcp.resource("imbi://namespace/{name}")
        async def read_namespace_resource(name: str) -> Dict[str, Any]:
            """Read a namespace resource."""
            return await self.read_resource(f"imbi://namespace/{name}")

        @self.mcp.resource("imbi://project/{namespace}/{name}")
        async def read_project_resource(namespace: str, name: str) -> Dict[str, Any]:
            """Read a project resource."""
            return await self.read_resource(f"imbi://project/{namespace}/{name}")

        @self.mcp.resource("imbi://project/{namespace}/{name}/{resource_type}")
        async def read_project_sub_resource(namespace: str, name: str, resource_type: str) -> Dict[str, Any]:
            """Read a project sub-resource."""
            return await self.read_resource(f"imbi://project/{namespace}/{name}/{resource_type}")

        @self.mcp.tool()
        async def list_namespaces() -> List[Dict[str, Any]]:
            """Returns the list of namespaces that are currently indexed from Imbi."""
            result = await self._make_request("/namespaces")
            return result

        @self.mcp.tool()
        async def list_components(
            limit: Optional[int] = None,
            token: Optional[str] = None
        ) -> Union[List[Dict[str, Any]], Dict[str, Any]]:
            """Returns the list of components with optional pagination.

            Args:
                limit: Optional page size (default: 25)
                token: Pagination token (returned in the next link) - Note: may not be supported by API

            Returns the API response. May be a list or dict depending on API response format.
            """
            params = {}
            if limit is not None:
                params["limit"] = limit
            # Note: token parameter may cause 500 error from API, only include if provided
            if token is not None:
                params["token"] = token

            try:
                result = await self._make_request("/components", params=params, preserve_pagination=True)
                # If result is a list, wrap it in a dict to match expected format
                if isinstance(result, list):
                    return {"data": result}
                return result
            except Exception as e:
                # If token parameter caused error, retry without it
                if token is not None and "500" in str(e):
                    params = {}
                    if limit is not None:
                        params["limit"] = limit
                    result = await self._make_request("/components", params=params, preserve_pagination=True)
                    if isinstance(result, list):
                        return {"data": result}
                    return result
                raise

        @self.mcp.tool()
        async def list_environments() -> List[Dict[str, Any]]:
            """Returns the list of environments that are currently indexed from Imbi."""
            result = await self._make_request("/environments")
            return result

        @self.mcp.tool()
        async def get_activity_feed(
            limit: Optional[int] = None,
            omit_user: Optional[str] = None,
            token: Optional[str] = None
        ) -> Union[List[Dict[str, Any]], Dict[str, Any]]:
            """Get the activity feed from Imbi with optional filters and pagination.

            Args:
                limit: Limit the number of records returned
                omit_user: Omit entries for the specified user
                token: Opaque pagination token - Note: may not be supported by API

            Returns the API response. May be a list or dict depending on API response format.
            """
            params = {}
            if limit is not None:
                params["limit"] = limit
            if omit_user is not None:
                params["omit_user"] = omit_user
            # Note: token parameter may cause 500 error from API, only include if provided
            if token is not None:
                params["token"] = token

            try:
                result = await self._make_request("/activity-feed", params=params, preserve_pagination=True)
                # If result is a list, wrap it in a dict to match expected format
                if isinstance(result, list):
                    return {"data": result}
                return result
            except Exception as e:
                # If token parameter caused error, retry without it
                if token is not None and "500" in str(e):
                    params = {}
                    if limit is not None:
                        params["limit"] = limit
                    if omit_user is not None:
                        params["omit_user"] = omit_user
                    result = await self._make_request("/activity-feed", params=params, preserve_pagination=True)
                    if isinstance(result, list):
                        return {"data": result}
                    return result
                raise

        @self.mcp.tool()
        async def list_projects(
            namespace_id: Optional[int] = None,
            project_type_id: Optional[int] = None,
            name: Optional[str] = None,
            include_archived: Optional[bool] = None,
            limit: Optional[int] = None,
            offset: Optional[int] = None,
            include: Optional[List[str]] = None
        ) -> Dict[str, Any]:
            """List projects in Imbi with optional filters and pagination.

            Returns the full API response including pagination metadata.
            """
            params = {}
            if namespace_id is not None:
                params["namespace_id"] = namespace_id
            if project_type_id is not None:
                params["project_type_id"] = project_type_id
            if name is not None:
                params["name"] = name
            if include_archived is not None:
                params["include_archived"] = include_archived
            if limit is not None:
                params["limit"] = limit
            if offset is not None:
                params["offset"] = offset

            # Get the full response with pagination metadata
            result = await self._make_request("/projects", params=params, preserve_pagination=True)

            # Handle field filtering like Rust implementation on the data array
            if isinstance(result, dict) and 'data' in result:
                data = result['data']
                if include is not None:
                    filtered_data = self._filter_projects_fields(data, include)
                else:
                    filtered_data = self._exclude_projects_metadata_fields(data)

                # Return full response with filtered data
                return {**result, 'data': filtered_data}
            else:
                # If no pagination metadata, handle as before but return in dict format
                if include is not None:
                    filtered_result = self._filter_projects_fields(result, include)
                else:
                    filtered_result = self._exclude_projects_metadata_fields(result)

                return {'data': filtered_result}

        @self.mcp.tool()
        async def list_project_types() -> List[Dict[str, Any]]:
            """Returns the list of project types that are currently indexed from Imbi."""
            result = await self._make_request("/project-types")
            return result

        @self.mcp.tool()
        async def list_groups() -> List[Dict[str, Any]]:
            """Returns the list of groups that are currently indexed from Imbi."""
            result = await self._make_request("/groups")
            return result

        @self.mcp.tool()
        async def get_status() -> Dict[str, Any]:
            """Get the current status of the Imbi service."""
            result = await self._make_request("/status")
            return result

        @self.mcp.tool()
        async def get_project_facts(project_ids: List[int]) -> Dict[str, Any]:
            """Get facts for multiple projects by their IDs."""
            if not project_ids:
                return {}

            # Use parallel requests like Rust implementation
            unique_ids = list(set(project_ids))  # Deduplicate
            semaphore = asyncio.Semaphore(self.parallel_limit)

            async def get_single_project_facts(project_id: int):
                async with semaphore:
                    try:
                        return await self._make_request(f"/projects/{project_id}/facts")
                    except Exception:
                        return {}

            tasks = [get_single_project_facts(pid) for pid in unique_ids]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            # Combine results
            combined = {}
            for i, result in enumerate(results):
                if not isinstance(result, Exception) and result:
                    project_id = unique_ids[i]
                    combined[str(project_id)] = result

            return combined

        @self.mcp.tool()
        async def get_project(project_ids: List[int]) -> List[Dict[str, Any]]:
            """Get detailed information about multiple projects by their IDs."""
            if not project_ids:
                return []

            # Use parallel requests like Rust implementation
            unique_ids = list(set(project_ids))  # Deduplicate
            semaphore = asyncio.Semaphore(self.parallel_limit)

            async def get_single_project(project_id: int):
                async with semaphore:
                    try:
                        return await self._make_request(f"/projects/{project_id}")
                    except Exception:
                        return None

            tasks = [get_single_project(pid) for pid in unique_ids]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            # Filter out None results
            valid_results = []
            for result in results:
                if not isinstance(result, Exception) and result is not None:
                    valid_results.append(result)

            return valid_results

        @self.mcp.tool()
        async def get_project_fact_types(project_ids: List[int]) -> Dict[str, Any]:
            """Get fact types for multiple projects by their IDs."""
            return await self._get_project_data_parallel(project_ids, "fact-types", "fact_types")

        @self.mcp.tool()
        async def get_project_fact_history(project_ids: List[int]) -> Dict[str, Any]:
            """Get fact history for multiple projects by their IDs."""
            return await self._get_project_data_parallel(project_ids, "fact-history", "fact_history")

        @self.mcp.tool()
        async def get_project_dependencies(project_ids: List[int]) -> Dict[str, Any]:
            """Get dependencies for multiple projects by their IDs."""
            return await self._get_project_data_parallel(project_ids, "dependencies", "dependencies")

        @self.mcp.tool()
        async def get_project_components(project_ids: List[int]) -> Dict[str, Any]:
            """Get components for multiple projects by their IDs."""
            return await self._get_project_data_parallel(project_ids, "components", "components")

        @self.mcp.tool()
        async def get_project_urls(project_ids: List[int]) -> Dict[str, Any]:
            """Get URLs for multiple projects by their IDs."""
            return await self._get_project_data_parallel(project_ids, "urls", "urls")

        @self.mcp.tool()
        async def get_project_notes(project_ids: List[int]) -> Dict[str, Any]:
            """Get notes for multiple projects by their IDs."""
            return await self._get_project_data_parallel(project_ids, "notes", "notes")

        @self.mcp.tool()
        async def get_project_note(project_id: int, note_id: int) -> Dict[str, Any]:
            """Get a specific note for a project by project ID and note ID."""
            result = await self._make_request(f"/projects/{project_id}/notes/{note_id}")
            return result

        @self.mcp.tool()
        async def get_project_links(project_ids: List[int], include: Optional[List[str]] = None) -> List[Dict[str, Any]]:
            """Get links for multiple projects by their IDs with optional field filtering."""
            if not project_ids:
                return []

            unique_ids = list(set(project_ids))  # Deduplicate
            semaphore = asyncio.Semaphore(self.parallel_limit)

            async def get_single_project_links(project_id: int):
                async with semaphore:
                    try:
                        return await self._make_request(f"/projects/{project_id}/links")
                    except Exception:
                        return []

            tasks = [get_single_project_links(pid) for pid in unique_ids]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            # Flatten and combine results
            all_links = []
            for result in results:
                if not isinstance(result, Exception) and isinstance(result, list):
                    all_links.extend(result)

            # Apply field filtering if requested
            if include is not None:
                metadata_fields = {"last_modified_at", "last_modified_by", "created_by", "created_at"}
                filtered_links = []
                for link in all_links:
                    if isinstance(link, dict):
                        filtered_link = {
                            k: v for k, v in link.items()
                            if k not in metadata_fields or k in include
                        }
                        filtered_links.append(filtered_link)
                return filtered_links

            return all_links

        @self.mcp.tool()
        async def get_component(component_id: int) -> Dict[str, Any]:
            """Get detailed information about a specific component by ID."""
            result = await self._make_request(f"/components/{component_id}")
            return result

        @self.mcp.tool()
        async def get_project_ssm_parameters(project_ids: List[int]) -> Dict[str, Any]:
            """Get SSM parameters for multiple projects by their IDs."""
            return await self._get_project_data_parallel(project_ids, "configuration/ssm", "ssm_parameters")

        @self.mcp.tool()
        async def batch_get_projects(
            project_ids: List[int],
            include_facts: bool = False,
            include_dependencies: bool = False,
            include_components: bool = False,
            include_urls: bool = False
        ) -> List[Dict[str, Any]]:
            """Efficiently get multiple projects and their related data in a single optimized request."""
            if not project_ids:
                return []

            unique_ids = list(set(project_ids))  # Deduplicate
            semaphore = asyncio.Semaphore(self.parallel_limit)

            async def get_project_with_data(project_id: int) -> Dict[str, Any]:
                async with semaphore:
                    try:
                        # Get base project data
                        project = await self._make_request(f"/projects/{project_id}")
                        if not project:
                            return {"id": project_id, "error": "Project not found"}

                        result = {"project": project}

                        # Fetch additional data if requested
                        additional_requests = []
                        if include_facts:
                            additional_requests.append(("facts", f"/projects/{project_id}/facts"))
                        if include_dependencies:
                            additional_requests.append(("dependencies", f"/projects/{project_id}/dependencies"))
                        if include_components:
                            additional_requests.append(("components", f"/projects/{project_id}/components"))
                        if include_urls:
                            additional_requests.append(("urls", f"/projects/{project_id}/urls"))

                        # Execute additional requests in parallel
                        if additional_requests:
                            additional_tasks = []
                            for data_key, endpoint in additional_requests:
                                additional_tasks.append(self._make_request(endpoint))

                            additional_results = await asyncio.gather(*additional_tasks, return_exceptions=True)

                            for i, (data_key, _) in enumerate(additional_requests):
                                additional_result = additional_results[i]
                                if not isinstance(additional_result, Exception):
                                    result[data_key] = additional_result

                        return result
                    except Exception as e:
                        return {"id": project_id, "error": str(e)}

            # Execute all requests concurrently
            tasks = [get_project_with_data(pid) for pid in unique_ids]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            # Filter out exceptions and return valid results
            valid_results = []
            for result in results:
                if not isinstance(result, Exception) and "error" not in result:
                    valid_results.append(result)

            return valid_results


    async def cleanup(self):
        """Clean up resources."""
        await self.client.aclose()


def create_server(base_url: str, api_token: Optional[str] = None, parallel_limit: int = 50) -> ImbiMCPServer:
    """Create and configure an Imbi MCP server."""
    return ImbiMCPServer(base_url, api_token, parallel_limit)