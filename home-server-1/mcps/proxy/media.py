"""One read-only stdio MCP per media service. Run behind the authenticated proxy."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Annotated, Literal

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

service = os.environ["MEDIA_SERVICE"]
if service not in {"sonarr", "radarr", "seerr"}:
    raise ValueError("Unknown media service")
tv = service == "sonarr"
mcp = FastMCP(service, log_level="WARNING")
read_only = ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True
)
client = httpx.Client(
    base_url=os.environ["MEDIA_URL"].rstrip("/")
    + ("/api/v1/" if service == "seerr" else "/api/v3/"),
    headers={"X-Api-Key": os.environ["MEDIA_API_KEY"]},
    follow_redirects=False,
    trust_env=False,
    timeout=12,
)
Page = Annotated[int, Field(ge=1, le=10000)]
Limit = Annotated[int, Field(ge=1, le=50)]
PositiveID = Annotated[int, Field(gt=0, le=2147483647)]


def get(path, **params):
    # Routes are supplied by the handlers below. No client-supplied paths or URLs.
    try:
        response = client.get(path, params=params)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        raise ValueError(
            f"{service} returned HTTP {exc.response.status_code}"
        ) from None
    except (httpx.RequestError, ValueError):
        raise ValueError(f"{service} unavailable or returned invalid data") from None


def pick(row, fields):
    return {k: row[k] for k in fields.split() if row.get(k) is not None}


def page_of(rows, page, limit):
    return {
        "total": len(rows),
        "page": page,
        "items": rows[(page - 1) * limit : page * limit],
    }


def quality(row):
    return (row.get("quality") or {}).get("quality", {}).get("name")


def movie(row):
    result = pick(
        row,
        "id title year tmdbId status monitored hasFile isAvailable sizeOnDisk "
        "inCinemas digitalRelease physicalRelease added",
    )
    if row.get("movieFile"):
        result["quality"] = quality(row["movieFile"])
    return result


def episode(row):
    result = pick(
        row, "seriesId seasonNumber episodeNumber title airDateUtc monitored hasFile"
    )
    if row.get("series"):
        result["seriesTitle"] = row["series"]["title"]
    return result


def arr_page(route, page, limit, transform, **params):
    data = get(route, page=page, pageSize=limit, **params)
    return {
        "total": data["totalRecords"],
        "page": page,
        "items": [transform(r) for r in data["records"]],
    }


def activity(row):
    result = pick(
        row,
        "id status trackedDownloadStatus trackedDownloadState size sizeleft "
        "timeleft estimatedCompletionTime eventType date seriesId episodeId movieId",
    )
    result["quality"] = quality(row)
    if tv:
        result["series"] = (row.get("series") or {}).get("title")
        result["episode"] = episode(row.get("episode") or {})
    else:
        result["movie"] = (row.get("movie") or {}).get("title")
    return result


if service in {"sonarr", "radarr"}:
    joins = (
        {"includeSeries": True, "includeEpisode": True}
        if tv
        else {"includeMovie": True}
    )
    subject = "TV episodes in Sonarr" if tv else "movies in Radarr"

    @mcp.tool(
        annotations=read_only,
        description=f"Check active downloads, queue progress and import status for {subject}.",
    )
    def queue(page: Page = 1, limit: Limit = 15) -> dict:
        return arr_page("queue", page, limit, activity, **joins)

    @mcp.tool(
        annotations=read_only,
        description=f"List recent grabs, imports, failures and other history for {subject}, newest first.",
    )
    def history(page: Page = 1, limit: Limit = 15) -> dict:
        return arr_page(
            "history",
            page,
            limit,
            activity,
            sortKey="date",
            sortDirection="descending",
            **joins,
        )

    @mcp.tool(
        annotations=read_only,
        description=f"Check the release calendar for {subject}. Use a YYYY-MM-DD start date, default today UTC.",
    )
    def calendar(
        start: date | None = None,
        days: Annotated[int, Field(ge=1, le=60)] = 7,
        page: Page = 1,
        limit: Limit = 20,
    ) -> dict:
        first = start or date.today()
        params = {"includeSeries": True} if tv else {}
        rows = get(
            "calendar",
            start=first.isoformat(),
            end=(first + timedelta(days=days)).isoformat(),
            **params,
        )
        return page_of([episode(r) if tv else movie(r) for r in rows], page, limit)

    @mcp.tool(
        annotations=read_only,
        description=f"Check {service.title()} health and version. Returns alert types without raw messages or paths.",
    )
    def health() -> dict:
        return {
            "version": get("system/status")["version"],
            "alerts": [pick(r, "source type") for r in get("health")],
        }

    @mcp.tool(
        annotations=read_only,
        description=f"Search the local library for {subject} by title, including alternative titles. Filter by monitored state or missing files.",
    )
    def library(
        query: str = "",
        monitored: bool | None = None,
        missing_only: bool = False,
        page: Page = 1,
        limit: Limit = 20,
    ) -> dict:
        results = []
        for row in get("series" if tv else "movie"):
            if monitored is not None and row["monitored"] != monitored:
                continue
            titles = [row["title"], row.get("originalTitle") or ""]
            titles.extend(
                a.get("title") or "" for a in (row.get("alternateTitles") or [])
            )
            if not any(query.strip().casefold() in t.casefold() for t in titles):
                continue
            if tv:
                stats = row.get("statistics") or {}
                if missing_only and stats.get("episodeFileCount", 0) >= stats.get(
                    "episodeCount", 0
                ):
                    continue
                item = pick(
                    row, "id title year tvdbId tmdbId status monitored nextAiring"
                )
                item.update(
                    pick(
                        stats,
                        "seasonCount episodeCount episodeFileCount totalEpisodeCount sizeOnDisk",
                    )
                )
            else:
                if missing_only and row["hasFile"]:
                    continue
                item = movie(row)
            results.append(item)
        return page_of(
            sorted(results, key=lambda x: x["title"].casefold()), page, limit
        )


if tv:

    @mcp.tool(annotations=read_only)
    def episodes(
        series_id: PositiveID,
        season: Annotated[int, Field(ge=0)] | None = None,
        missing_only: bool = False,
        page: Page = 1,
        limit: Limit = 25,
    ) -> dict:
        """List Sonarr episodes by local series ID from library. Missing-only includes unaired episodes without a file."""
        rows = get("episode", seriesId=series_id)
        return page_of(
            [
                episode(r)
                for r in rows
                if (season is None or r["seasonNumber"] == season)
                and (not missing_only or not r["hasFile"])
            ],
            page,
            limit,
        )

    @mcp.tool(annotations=read_only)
    def missing(page: Page = 1, limit: Limit = 20) -> dict:
        """List monitored, already aired episodes from Sonarr's Wanted Missing view."""
        return arr_page(
            "wanted/missing",
            page,
            limit,
            episode,
            includeSeries=True,
            sortKey="airDateUtc",
            sortDirection="descending",
        )


REQUEST = {1: "pending", 2: "approved", 3: "declined", 4: "failed", 5: "completed"}
MEDIA = {
    1: "unknown",
    2: "pending",
    3: "processing",
    4: "partially available",
    5: "available",
    6: "blocklisted",
    7: "deleted",
}


def availability(media):
    return {
        "availability": MEDIA.get(media.get("status"), "unknown"),
        "availability4k": MEDIA.get(media.get("status4k"), "unknown"),
    }


def request_info(row):
    result = pick(row, "id type is4k createdAt updatedAt")
    result["status"] = REQUEST.get(row["status"], "unknown")
    result["seasons"] = [s["seasonNumber"] for s in (row.get("seasons") or [])]
    media = row.get("media") or {}
    result.update(pick(media, "tmdbId tvdbId"))
    result.update(availability(media))
    if row["type"] in ("movie", "tv") and media.get("tmdbId"):
        try:
            details = get(f"{row['type']}/{int(media['tmdbId'])}")
            result["title"] = details.get("title") or details.get("name")
        except ValueError:
            result["title"] = None
    return result


if service == "seerr":

    @mcp.tool(annotations=read_only)
    def request_counts() -> dict:
        """Summarize Seerr movie and TV requests by approval and availability status."""
        return pick(
            get("request/count"),
            "total movie tv pending approved declined processing available completed",
        )

    @mcp.tool(annotations=read_only)
    def requests_list(
        status: Literal[
            "all",
            "pending",
            "approved",
            "processing",
            "available",
            "unavailable",
            "failed",
            "deleted",
            "completed",
        ] = "all",
        page: Page = 1,
        limit: Annotated[int, Field(ge=1, le=10)] = 5,
    ) -> dict:
        """List recent Seerr requests, titles, seasons and fulfillment status without requester identities."""
        data = get(
            "request", filter=status, sort="added", take=limit, skip=(page - 1) * limit
        )
        with ThreadPoolExecutor(max_workers=3) as pool:
            return {
                "total": data["pageInfo"]["results"],
                "page": page,
                "items": list(pool.map(request_info, data["results"])),
            }

    @mcp.tool(annotations=read_only)
    def request_status(request_id: PositiveID) -> dict:
        """Check one Seerr request by request ID, including approval, seasons and media availability."""
        return request_info(get(f"request/{request_id}"))

    @mcp.tool(annotations=read_only)
    def search(
        query: Annotated[str, Field(min_length=1, max_length=120)],
        page: Annotated[int, Field(ge=1, le=500)] = 1,
    ) -> dict:
        """Search Seerr for movie and TV titles and check availability. Seerr may send the query to TMDB."""
        data = get("search", query=query, page=page)
        items = []
        for row in data["results"]:
            if row["mediaType"] in ("movie", "tv"):
                item = pick(row, "mediaType title name releaseDate firstAirDate")
                item["tmdbId"] = row["id"]
                item.update(availability(row.get("mediaInfo") or {}))
                items.append(item)
        return {"page": page, "totalPages": data["totalPages"], "items": items}


if __name__ == "__main__":
    mcp.run(transport="stdio")
