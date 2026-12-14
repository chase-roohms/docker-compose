"""AniList tools with opt-in list management behind the HomeLab MCP proxy."""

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
WRITABLE = bool(TOKEN) and os.getenv("ANILIST_READ_ONLY", "true").lower() == "false"
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=True)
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


ENTRY = """
    id mediaId status progress progressVolumes score score100: score(format: POINT_100)
    media { type title { english romaji } siteUrl }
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
                    id status score progress progressVolumes repeat updatedAt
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
    """Get title details by AniList media ID. When signed in, includes the owner's
    mediaListEntry with its separate entry ID, status, score and progress if saved."""
    data = await query(
        """
        query($id:Int!) {
            Media(id:$id) { """
        + MEDIA
        + """
                """
        + ("mediaListEntry { " + ENTRY + " }" if TOKEN else "")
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


async def lookup(media_id: int) -> dict:
    if not WRITABLE:
        raise ValueError("AniList list management is disabled.")
    result = await query(
        """query($id:Int!) {
            Viewer { name }
            Media(id:$id) {
                type episodes chapters volumes
                mediaListEntry { """
        + ENTRY
        + """ }
            }
        }""",
        id=media_id,
    )
    if USERNAME and result["Viewer"]["name"].casefold() != USERNAME.casefold():
        raise ValueError("AniList token does not match ANILIST_USERNAME.")
    return result["Media"]


async def add_to_watchlist(media_id: Positive) -> dict:
    """Add an anime or manga by AniList media ID to the owner's PLANNING list.
    Existing entries keep their current status, progress and rating."""
    entry = (await lookup(media_id))["mediaListEntry"]
    if entry:
        return {"added": False, "entry": entry}
    result = await query(
        """mutation($mediaId:Int!) {
            SaveMediaListEntry(mediaId:$mediaId, status:PLANNING) { """
        + ENTRY
        + """ }
        }""",
        mediaId=media_id,
    )
    return {"added": True, "entry": result["SaveMediaListEntry"]}


async def update_list_entry(
    media_id: Positive,
    status: Status | None = None,
    progress: Annotated[int, Field(ge=0)] | None = None,
    volumes: Annotated[int, Field(ge=0)] | None = None,
    score_100: Annotated[int, Field(ge=0, le=100)] | None = None,
) -> dict:
    """Update only specified fields of the owner's existing anime or manga entry.
    Use an AniList media ID. Add missing titles with add_to_watchlist first.
    CURRENT means watching/reading, PLANNING means backlog. Progress is the absolute
    episode or chapter count. Volumes apply to manga. Rate on 0–100 (8/10 = 80,
    0 clears the rating). AniList converts to the account's score format."""
    changes = {
        "status": ("MediaListStatus", status),
        "progress": ("Int", progress),
        "progressVolumes": ("Int", volumes),
        "scoreRaw": ("Int", score_100),
    }
    fields = {key: value for key, (_, value) in changes.items() if value is not None}
    if not fields:
        raise ValueError("Specify status, progress, volumes or score_100.")
    media = await lookup(media_id)
    entry = media["mediaListEntry"]
    if not entry:
        raise ValueError("Title not on the list. Use add_to_watchlist first.")
    if volumes is not None and media["type"] != "MANGA":
        raise ValueError("Only manga entries support volume progress.")
    total = media["episodes"] if media["type"] == "ANIME" else media["chapters"]
    if progress is not None and total and progress > total:
        raise ValueError(f"Progress exceeds the known total ({total}).")
    if volumes is not None and media["volumes"] and volumes > media["volumes"]:
        raise ValueError("Volume progress exceeds the known total.")
    # Only fixed field names enter the document. Never send null for omitted fields.
    types = ", ".join(f"${key}:{changes[key][0]}!" for key in fields)
    args = ", ".join(f"{key}:${key}" for key in fields)
    result = await query(
        f"mutation($id:Int!,{types}) {{ SaveMediaListEntry(id:$id,{args}) {{ "
        + ENTRY
        + " } }",
        id=entry["id"],
        **fields,
    )
    return result["SaveMediaListEntry"]


async def remove_list_entry(
    media_id: Positive, entry_id: Positive, confirm: bool
) -> dict:
    """Remove a title and its saved progress, rating and notes from the owner's list.
    Only use for an explicit removal request. Verify the AniList media ID and the
    separate mediaListEntry.id with get_media, then pass both and confirm=true."""
    if confirm is not True:
        raise ValueError("Removal requires confirm=true.")
    entry = (await lookup(media_id))["mediaListEntry"]
    if not entry or entry["id"] != entry_id:
        raise ValueError("Entry missing or changed. Recheck get_media before removing.")
    result = await query(
        "mutation($id:Int!) { DeleteMediaListEntry(id:$id) { deleted } }", id=entry_id
    )
    return {"media_id": media_id, "deleted": result["DeleteMediaListEntry"]["deleted"]}


if WRITABLE:
    mcp.tool(
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=True,
        )
    )(add_to_watchlist)
    mcp.tool(annotations=WRITE)(update_list_entry)
    mcp.tool(annotations=WRITE)(remove_list_entry)


if __name__ == "__main__":
    mcp.run(transport="stdio")
