"""Read-only AniList tools behind the HomeLab MCP proxy."""

import os
from typing import Annotated, Literal

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

mcp = FastMCP("AniList")
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True)
USERNAME = os.getenv("ANILIST_USERNAME", "").strip()
TOKEN = os.getenv("ANILIST_ACCESS_TOKEN", "").strip()
Kind = Literal["ANIME", "MANGA"]
Status = Literal["CURRENT", "PLANNING", "COMPLETED", "DROPPED", "PAUSED", "REPEATING"]
Positive = Annotated[int, Field(ge=1)]
Size = Annotated[int, Field(ge=1, le=25)]
MEDIA = """
    id siteUrl title { english romaji native } type format status
    season seasonYear genres episodes chapters volumes averageScore
    nextAiringEpisode { episode airingAt }
"""
PROFILE = """
    id name siteUrl statistics {
        anime { count minutesWatched episodesWatched meanScore }
        manga { count chaptersRead volumesRead meanScore }
    }
"""


async def query(document: str, **variables):
    # Explicit null filters can silently produce empty searches and lists.
    variables = {k: v for k, v in variables.items() if v is not None}
    headers = {"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}
    async with httpx.AsyncClient(timeout=15, headers=headers) as client:
        response = await client.post(
            "https://graphql.anilist.co",
            json={"query": document, "variables": variables},
        )
    if response.status_code == 429:
        delay = response.headers.get("Retry-After", "60")
        raise ValueError(f"AniList rate limit reached. Retry after {delay} seconds.")
    if response.status_code == 401:
        raise ValueError("AniList rejected the configured access token.")
    if response.status_code == 404:
        raise ValueError("AniList could not find a visible match.")
    response.raise_for_status()
    result = response.json()
    if result.get("errors"):
        raise ValueError(result["errors"][0]["message"])
    return result["data"]


@mcp.tool(annotations=READ)
async def get_profile(username: str | None = None) -> dict:
    """Read AniList profile and anime/manga stats. Omit username for the configured account.
    AniList aggregate counts can lag behind entries. Use get_list to check actual titles."""
    if not username and TOKEN:
        return (await query("query { Viewer { " + PROFILE + " } }"))["Viewer"]
    name = username or USERNAME
    if not name:
        raise ValueError("Provide a username or configure ANILIST_USERNAME.")
    return (
        await query(
            "query($name:String!) { User(name:$name) { " + PROFILE + " } }", name=name
        )
    )["User"]


@mcp.tool(annotations=READ)
async def get_list(
    kind: Kind = "ANIME",
    status: Status | None = None,
    username: str | None = None,
    page: Positive = 1,
    limit: Size = 15,
    sort: Literal[
        "UPDATED_TIME_DESC", "SCORE_DESC", "MEDIA_TITLE_ROMAJI"
    ] = "UPDATED_TIME_DESC",
) -> dict:
    """Read an AniList watchlist or reading list with progress and scores. Omit username for
    the configured account. CURRENT means watching or reading. PLANNING means the backlog."""
    name = username or USERNAME
    uid = None
    if not username and TOKEN:
        uid = (await query("query { Viewer { id } }"))["Viewer"]["id"]
        name = None
    if not (name or uid):
        raise ValueError("Provide a username or configure ANILIST_USERNAME.")
    data = await query(
        """
        query($name:String,$uid:Int,$kind:MediaType!,$status:MediaListStatus,
              $page:Int!,$limit:Int!,$sort:[MediaListSort]) {
            Page(page:$page,perPage:$limit) {
                pageInfo { currentPage hasNextPage }
                mediaList(userName:$name,userId:$uid,type:$kind,status:$status,sort:$sort) {
                    status score progress progressVolumes repeat updatedAt
                    media { """
        + MEDIA
        + """ }
                }
            }
        }""",
        name=name,
        uid=uid,
        kind=kind,
        status=status,
        page=page,
        limit=limit,
        sort=[sort],
    )
    return data["Page"]


@mcp.tool(annotations=READ)
async def search_media(
    title: str | None = None,
    kind: Kind = "ANIME",
    genre: str | None = None,
    year: int | None = None,
    season: Literal["WINTER", "SPRING", "SUMMER", "FALL"] | None = None,
    sort: Literal["SEARCH_MATCH", "POPULARITY_DESC", "SCORE_DESC", "TRENDING_DESC"]
    | None = None,
    page: Positive = 1,
    limit: Size = 10,
) -> dict:
    """Search AniList titles or browse by genre, season and year. Returns IDs for details
    and recommendations. Defaults to closest match for a title, otherwise most popular."""
    data = await query(
        """
        query($title:String,$kind:MediaType!,$genre:String,$year:Int,$season:MediaSeason,
              $page:Int!,$limit:Int!,$sort:[MediaSort]) {
            Page(page:$page,perPage:$limit) {
                pageInfo { currentPage hasNextPage }
                media(search:$title,type:$kind,genre:$genre,seasonYear:$year,
                      season:$season,sort:$sort) { """
        + MEDIA
        + """ }
            }
        }""",
        title=title,
        kind=kind,
        genre=genre,
        year=year,
        season=season,
        page=page,
        limit=limit,
        sort=[sort or ("SEARCH_MATCH" if title else "POPULARITY_DESC")],
    )
    return data["Page"]


@mcp.tool(annotations=READ)
async def get_media(media_id: Positive) -> dict:
    """Get anime or manga details, synopsis, next episode, studios and related titles by AniList ID."""
    data = await query(
        """
        query($id:Int!) {
            Media(id:$id) { """
        + MEDIA
        + """
                description(asHtml:false) synonyms duration source popularity
                startDate { year month day } endDate { year month day }
                studios(isMain:true) { nodes { name } }
                relations { edges { relationType node { id type title { romaji english } } } }
            }
        }""",
        id=media_id,
    )
    return data["Media"]


@mcp.tool(annotations=READ)
async def get_recommendations(
    media_id: Positive, page: Positive = 1, limit: Size = 10
) -> dict:
    """Find titles recommended by AniList users for an anime or manga ID, highest rated first."""
    data = await query(
        """
        query($id:Int!,$page:Int!,$limit:Int!) {
            Media(id:$id) {
                recommendations(page:$page,perPage:$limit,sort:[RATING_DESC]) {
                    pageInfo { currentPage hasNextPage }
                    nodes { rating mediaRecommendation { """
        + MEDIA
        + """ } }
                }
            }
        }""",
        id=media_id,
        page=page,
        limit=limit,
    )
    return data["Media"]["recommendations"]


if __name__ == "__main__":
    mcp.run(transport="stdio")
