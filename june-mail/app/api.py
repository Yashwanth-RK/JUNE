"""
FastAPI web API server for June Mail.

Provides REST endpoints for all pipeline functionality:
- Run pipeline
- Search/filter threads
- Get thread details
- Manage index
- Generate dashboard
"""

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

# Add the app directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import config as config_module
from app import dashboard as dashboard_module
from app import enrich as enrich_module
from app import index as index_module
from app import pipeline
from app import search
from app import state as state_module
from app.pipeline import BASE_DIR, DATA_DIR, DEFAULT_OUTPUT

app = FastAPI(
    title="June Mail API",
    description="Local Gmail reader with structured output and search",
    version="0.5.0",
)

# Pydantic models for request/response

class PipelineRequest(BaseModel):
    max_results: int = 10
    labels: List[str] = ["INBOX"]
    incremental: bool = False
    state_path: Optional[str] = None
    reset_state: bool = False
    query: Optional[str] = None
    category: Optional[str] = None
    deadline: bool = False
    action: bool = False
    has_attachment: bool = False
    has_link: bool = False
    ai: bool = False
    ollama_model: str = enrich_module.DEFAULT_MODEL
    ollama_host: str = enrich_module.DEFAULT_HOST
    output_path: Optional[str] = None
    no_write: bool = False
    index: bool = False
    index_path: Optional[str] = None
    dashboard: bool = False
    dashboard_path: Optional[str] = None

class PipelineResponse(BaseModel):
    message_count: int
    thread_count: int
    deadline_count: int
    action_count: int
    link_count: int
    attachment_count: int
    category_counts: Dict[str, int]
    output_path: str
    dashboard_path: Optional[str] = None
    index_updated: bool = False
    ai_enriched: int = 0

class SearchRequest(BaseModel):
    q: str = ""
    category: Optional[str] = None
    has_deadline: Optional[bool] = None
    has_action: Optional[bool] = None
    has_attachment: Optional[bool] = None
    has_link: Optional[bool] = None
    limit: int = 50
    index_path: Optional[str] = None

class IndexRebuildRequest(BaseModel):
    json_path: Optional[str] = None
    index_path: Optional[str] = None

class ThreadDetailResponse(BaseModel):
    thread_id: str
    subject: str
    body: str
    senders: List[str]
    category: str
    category_confidence: float
    message_count: int
    reply_count: int
    attachment_count: int
    latest_date: str
    links: List[Dict[str, Any]]
    actions: List[Dict[str, Any]]
    dates_found: List[Dict[str, Any]]
    features: Dict[str, Any]
    ai: Optional[Dict[str, Any]] = None


# Helpers

def _get_state(path):
    if path and os.path.exists(path):
        return state_module.load_state(path)
    return state_module.SyncState()


def _run_pipeline(req: PipelineRequest):
    sync_state = None
    if req.incremental:
        if req.reset_state:
            sync_state = state_module.SyncState()
        else:
            sync_state = _get_state(req.state_path or state_module.DEFAULT_STATE_PATH)

    threads, result = pipeline.run_pipeline(
        max_results=req.max_results,
        label_ids=tuple(req.labels),
        sync_state=sync_state,
    )

    if req.incremental and sync_state is not None:
        state_module.save_state(sync_state, req.state_path or state_module.DEFAULT_STATE_PATH)

    # Apply filters
    total_before = len(threads)
    threads = search.filter_threads(
        threads,
        query=req.query,
        category=req.category,
        has_deadline=True if req.deadline else None,
        has_action=True if req.action else None,
        has_attachment=True if req.has_attachment else None,
        has_link=True if req.has_link else None,
    )
    filtered_out = total_before - len(threads)

    # AI enrichment
    ai_enriched = 0
    if req.ai and threads:
        enricher = enrich_module.OllamaEnricher(
            host=req.ollama_host,
            model=req.ollama_model,
        )
        try:
            ai_enriched = enricher.enrich_threads(threads)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"AI enrichment failed: {exc}")

    # Write JSON output
    output_path = req.output_path or DEFAULT_OUTPUT
    if not req.no_write:
        pipeline.write_output(
            threads,
            output_path=output_path,
            generated_at=result.generated_at,
            max_results=req.max_results,
        )

    # Generate dashboard
    dashboard_path = None
    if req.dashboard and threads:
        dashboard_path = req.dashboard_path or dashboard_module.DEFAULT_DASHBOARD
        dashboard_module.write_dashboard(
            threads,
            output_path=dashboard_path,
            generated_at=result.generated_at,
            max_results=req.max_results,
        )

    # Update index
    index_updated = False
    if req.index and threads:
        index_path = req.index_path or index_module.DEFAULT_INDEX_PATH
        index_module.upsert_threads(threads, index_path)
        index_updated = True

    return PipelineResponse(
        message_count=result.message_count,
        thread_count=result.thread_count,
        deadline_count=result.deadline_count,
        action_count=result.action_count,
        link_count=result.link_count,
        attachment_count=result.attachment_count,
        category_counts=result.category_counts,
        output_path=output_path if not req.no_write else "(not written)",
        dashboard_path=dashboard_path,
        index_updated=index_updated,
        ai_enriched=ai_enriched,
    )


# API Routes

@app.get("/")
async def root():
    return {
        "name": "June Mail API",
        "version": "0.5.0",
        "docs": "/docs",
        "endpoints": {
            "pipeline": "/api/pipeline",
            "search": "/api/search",
            "threads": "/api/threads",
            "index": "/api/index",
            "dashboard": "/api/dashboard",
            "stats": "/api/stats",
        },
    }


@app.post("/api/pipeline", response_model=PipelineResponse)
async def run_pipeline(req: PipelineRequest):
    """Run the full email processing pipeline."""
    try:
        return _run_pipeline(req)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/search")
async def search_threads(req: SearchRequest):
    """Search threads using the SQLite FTS5 index."""
    try:
        index_path = req.index_path or index_module.DEFAULT_INDEX_PATH
        if not os.path.exists(index_path):
            raise HTTPException(status_code=404, detail="Index not found. Run with --index first.")

        results = index_module.search_threads(
            req.q,
            path=index_path,
            limit=req.limit,
            category=req.category,
            has_deadline=req.has_deadline,
            has_action=req.has_action,
            has_attachment=req.has_attachment,
            has_link=req.has_link,
        )
        return {"results": results, "count": len(results)}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/threads/{thread_id}", response_model=ThreadDetailResponse)
async def get_thread(thread_id: str, index_path: Optional[str] = Query(None)):
    """Get full details for a single thread."""
    path = index_path or index_module.DEFAULT_INDEX_PATH
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Index not found")

    thread = index_module.get_thread(thread_id, path)
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")

    return ThreadDetailResponse(**thread)


@app.get("/api/threads")
async def list_threads(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    category: Optional[str] = Query(None),
    has_deadline: Optional[bool] = Query(None),
    has_action: Optional[bool] = Query(None),
    has_attachment: Optional[bool] = Query(None),
    has_link: Optional[bool] = Query(None),
    index_path: Optional[str] = Query(None),
):
    """List threads with optional filters."""
    path = index_path or index_module.DEFAULT_INDEX_PATH
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Index not found")

    # Build query for index_module.search_threads with empty query
    results = index_module.search_threads(
        "",
        path=path,
        limit=limit + offset,  # We'll slice after
        category=category,
        has_deadline=has_deadline,
        has_action=has_action,
        has_attachment=has_attachment,
        has_link=has_link,
    )

    paginated = results[offset:offset + limit]
    return {
        "threads": paginated,
        "count": len(paginated),
        "total": len(results),
        "offset": offset,
        "limit": limit,
    }


@app.post("/api/index/rebuild")
async def rebuild_index(req: IndexRebuildRequest):
    """Rebuild the search index from JSON output."""
    try:
        json_path = req.json_path or DEFAULT_OUTPUT
        index_path = req.index_path or index_module.DEFAULT_INDEX_PATH

        if not os.path.exists(json_path):
            raise HTTPException(status_code=404, detail=f"JSON file not found: {json_path}")

        count = index_module.rebuild_from_json(json_path, index_path)
        return {"indexed": count, "index_path": index_path}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/index/update")
async def update_index(threads: List[Dict[str, Any]], index_path: Optional[str] = Query(None)):
    """Update the index with new threads."""
    try:
        path = index_path or index_module.DEFAULT_INDEX_PATH
        count = index_module.upsert_threads(threads, path)
        return {"updated": count, "index_path": path}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/index/stats")
async def index_stats(index_path: Optional[str] = Query(None)):
    """Get index statistics."""
    try:
        path = index_path or index_module.DEFAULT_INDEX_PATH
        if not os.path.exists(path):
            raise HTTPException(status_code=404, detail="Index not found")

        stats = index_module.get_stats(path)
        return stats
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/dashboard")
async def generate_dashboard(
    json_path: Optional[str] = Query(None),
    output_path: Optional[str] = Query(None),
):
    """Generate HTML dashboard from JSON output."""
    try:
        jp = json_path or DEFAULT_OUTPUT
        op = output_path or dashboard_module.DEFAULT_DASHBOARD

        if not os.path.exists(jp):
            raise HTTPException(status_code=404, detail=f"JSON file not found: {jp}")

        dashboard_module.generate_from_file(jp, op)
        return {"dashboard": op, "status": "generated"}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/dashboard")
async def get_dashboard(dashboard_path: Optional[str] = Query(None)):
    """Serve the generated dashboard HTML file."""
    path = dashboard_path or dashboard_module.DEFAULT_DASHBOARD
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Dashboard not found. Generate it first.")

    return FileResponse(path, media_type="text/html")


@app.get("/api/export/csv")
async def export_csv(
    json_path: Optional[str] = Query(None),
    output_path: Optional[str] = Query(None),
):
    """Export threads to CSV."""
    try:
        jp = json_path or DEFAULT_OUTPUT
        if not os.path.exists(jp):
            raise HTTPException(status_code=404, detail=f"JSON file not found: {jp}")

        with open(jp, 'r', encoding='utf-8') as f:
            data = json.load(f)

        threads = data.get('threads', [])

        # Flatten threads to CSV rows
        import csv
        import io

        op = output_path or os.path.join(DATA_DIR, "export.csv")
        os.makedirs(os.path.dirname(op), exist_ok=True)

        fieldnames = [
            "thread_id", "subject", "category", "category_confidence",
            "message_count", "reply_count", "attachment_count",
            "latest_sender", "latest_date",
            "has_deadline", "has_action", "has_link",
            "link_count", "action_count", "deadline_count",
            "body_preview",
        ]

        with open(op, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()

            for t in threads:
                features = t.get('features', {})
                writer.writerow({
                    "thread_id": t.get('thread_id', ''),
                    "subject": t.get('subject', ''),
                    "category": t.get('category', ''),
                    "category_confidence": t.get('category_confidence', 0),
                    "message_count": t.get('message_count', 0),
                    "reply_count": t.get('reply_count', 0),
                    "attachment_count": t.get('attachment_count', 0),
                    "latest_sender": t.get('latest_sender', ''),
                    "latest_date": t.get('latest_date', ''),
                    "has_deadline": features.get('has_deadline', False),
                    "has_action": features.get('has_action', False),
                    "has_link": features.get('has_any_link', False),
                    "link_count": features.get('link_count', 0),
                    "action_count": features.get('action_count', 0),
                    "deadline_count": features.get('deadline_count', 0),
                    "body_preview": (t.get('body', '')[:200]).replace('\n', ' '),
                })

        return {"csv_path": op, "rows": len(threads)}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/export/markdown")
async def export_markdown(
    json_path: Optional[str] = Query(None),
    output_path: Optional[str] = Query(None),
):
    """Export threads to Markdown."""
    try:
        jp = json_path or DEFAULT_OUTPUT
        if not os.path.exists(jp):
            raise HTTPException(status_code=404, detail=f"JSON file not found: {jp}")

        with open(jp, 'r', encoding='utf-8') as f:
            data = json.load(f)

        threads = data.get('threads', [])

        op = output_path or os.path.join(DATA_DIR, "export.md")
        os.makedirs(os.path.dirname(op), exist_ok=True)

        with open(op, 'w', encoding='utf-8') as f:
            f.write("# June Mail Export\n\n")
            f.write(f"Generated: {datetime.now().isoformat()}\n")
            f.write(f"Total threads: {len(threads)}\n\n")

            for t in threads:
                features = t.get('features', {})
                f.write(f"## {t.get('subject', '(no subject)')}\n\n")
                f.write(f"- **Thread ID:** {t.get('thread_id', '')}\n")
                f.write(f"- **Category:** {t.get('category', 'general')} ({t.get('category_confidence', 0):.0%})\n")
                f.write(f"- **Messages:** {t.get('message_count', 0)}\n")
                f.write(f"- **Senders:** {', '.join(t.get('senders', []))}\n")
                f.write(f"- **Latest date:** {t.get('latest_date', '')}\n")

                if features.get('has_deadline'):
                    f.write(f"- **Deadlines:** {features.get('deadline_count', 0)}\n")
                if features.get('has_action'):
                    f.write(f"- **Actions:** {features.get('action_count', 0)}\n")
                if features.get('has_link'):
                    f.write(f"- **Links:** {features.get('link_count', 0)}\n")
                if t.get('attachment_count', 0):
                    f.write(f"- **Attachments:** {t.get('attachment_count', 0)}\n")

                if t.get('ai'):
                    f.write(f"- **AI Sentiment:** {t['ai'].get('sentiment', 'unknown')}\n")
                    f.write(f"- **AI Urgency:** {t['ai'].get('urgency', 'unknown')}\n")
                    f.write(f"- **AI Summary:** {t['ai'].get('summary', '')}\n")

                f.write("\n---\n\n")

        return {"markdown_path": op, "threads": len(threads)}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/config")
async def get_config():
    """Get current configuration (defaults + config.toml)."""
    config = config_module.get_config()
    return {"config": config}


@app.post("/api/config")
async def set_config(config_updates: Dict[str, Any]):
    """Note: This only returns merged config; actual file write not implemented."""
    # In a real app, you'd write to config.toml
    current = config_module.get_config()
    current.update(config_updates)
    return {"config": current, "note": "Changes not persisted to file"}


def create_app():
    """Factory for testing."""
    return app


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8080)