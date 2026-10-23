"""
Static HTML dashboard generator for June Mail.

Reads the processed_emails.json output and writes a self-contained
HTML file with embedded CSS/JS for browsing threads offline.
"""

import json
import os
from datetime import datetime

from .pipeline import BASE_DIR, DATA_DIR, DEFAULT_OUTPUT

DEFAULT_DASHBOARD = os.path.join(DATA_DIR, "dashboard.html")


CSS = """
* { box-sizing: border-box; }
body { font-family: system-ui, -apple-system, sans-serif; margin: 0; background: #f5f5f5; color: #333; }
.container { max-width: 1000px; margin: 0 auto; padding: 20px; }
header { margin-bottom: 20px; }
header h1 { margin: 0 0 8px; font-size: 1.8rem; }
.meta { color: #666; font-size: 0.9rem; }
.toolbar { display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 20px; align-items: center; background: white; padding: 16px; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
#search { flex: 1; min-width: 200px; padding: 8px 12px; border: 1px solid #ddd; border-radius: 4px; font-size: 1rem; }
#search:focus { outline: none; border-color: #0066cc; }
#category-filter { padding: 8px 12px; border: 1px solid #ddd; border-radius: 4px; font-size: 0.9rem; }
label { display: flex; align-items: center; gap: 4px; font-size: 0.85rem; color: #555; cursor: pointer; }
.badge { margin-left: auto; background: #0066cc; color: white; padding: 4px 10px; border-radius: 12px; font-size: 0.8rem; font-weight: 600; }
.thread { background: white; border-radius: 8px; margin-bottom: 12px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); overflow: hidden; transition: box-shadow 0.2s; }
.thread:hover { box-shadow: 0 4px 12px rgba(0,0,0,0.1); }
.thread-header { padding: 16px; cursor: pointer; display: flex; flex-wrap: wrap; gap: 12px; align-items: center; border-bottom: 1px solid #eee; }
.thread-header:hover { background: #fafafa; }
.thread-main { flex: 1; min-width: 250px; }
.thread-subject { font-weight: 600; font-size: 1rem; margin-bottom: 4px; color: #222; }
.thread-meta { display: flex; gap: 16px; font-size: 0.8rem; color: #666; flex-wrap: wrap; }
.thread-badges { display: flex; gap: 6px; flex-wrap: wrap; }
.badge-tag { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 0.7rem; font-weight: 600; text-transform: uppercase; }
.badge-category { background: #e3f2fd; color: #1565c0; }
.badge-deadline { background: #fff3e0; color: #e65100; }
.badge-action { background: #e8f5e9; color: #2e7d32; }
.badge-attachment { background: #f3e5f5; color: #7b1fa2; }
.badge-link { background: #e0f7fa; color: #006064; }
.badge-ai { background: #fce4ec; color: #c2185b; }
.thread-toggle { color: #999; font-size: 1.2rem; user-select: none; }
.thread-body { padding: 0 16px 16px; display: none; border-top: 1px solid #eee; }
.thread-body.open { display: block; animation: slideDown 0.2s ease; }
@keyframes slideDown { from { opacity: 0; transform: translateY(-8px); } to { opacity: 1; transform: translateY(0); } }
.thread-detail { margin-top: 12px; }
.detail-row { display: flex; gap: 12px; margin-bottom: 8px; flex-wrap: wrap; }
.detail-label { font-weight: 600; color: #555; min-width: 100px; font-size: 0.85rem; }
.detail-value { color: #333; font-size: 0.85rem; flex: 1; }
.detail-value a { color: #0066cc; text-decoration: none; }
.detail-value a:hover { text-decoration: underline; }
.links-list { display: flex; flex-direction: column; gap: 4px; }
.link-item { padding: 6px 10px; background: #fafafa; border-radius: 4px; font-size: 0.8rem; word-break: break-all; }
.link-item a { color: #0066cc; text-decoration: none; }
.link-kind { display: inline-block; width: 80px; font-weight: 600; color: #666; font-size: 0.75rem; }
.hidden { display: none !important; }
.empty-state { text-align: center; padding: 40px; color: #999; }
.stats-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 12px; margin-bottom: 20px; }
.stat-card { background: white; padding: 16px; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); text-align: center; }
.stat-value { font-size: 2rem; font-weight: 700; color: #0066cc; }
.stat-label { font-size: 0.8rem; color: #666; text-transform: uppercase; }
.ai-section { margin-top: 12px; padding: 12px; background: #fff8f0; border-radius: 6px; border-left: 3px solid #ff9800; }
.ai-label { font-weight: 600; color: #e65100; font-size: 0.8rem; margin-bottom: 6px; }
.ai-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.ai-tag { background: #ffe0b2; color: #e65100; padding: 2px 8px; border-radius: 10px; font-size: 0.7rem; }
"""


JS = """
const threadData = {threads_json};

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function formatDate(iso) {
    if (!iso) return '';
    try {
        return new Date(iso).toLocaleString();
    } catch { return iso; }
}

function renderThreads(threads) {
    const container = document.getElementById('threads');
    const countBadge = document.getElementById('count-badge');

    if (!threads.length) {
        container.innerHTML = '<div class="empty-state">No threads match your filters.</div>';
        countBadge.textContent = '0 threads';
        return;
    }

    countBadge.textContent = threads.length + ' thread' + (threads.length !== 1 ? 's' : '');

    container.innerHTML = threads.map(function(t, i) {
        return (
            '<div class="thread" data-index="' + i + '">' +
                '<div class="thread-header" onclick="toggleThread(' + i + ')">' +
                    '<div class="thread-main">' +
                        '<div class="thread-subject">' + escapeHtml(t.subject || '(no subject)') + '</div>' +
                        '<div class="thread-meta">' +
                            '<span>' + t.message_count + ' message' + (t.message_count !== 1 ? 's' : '') + '</span>' +
                            '<span>' + (t.links ? t.links.length : 0) + ' link' + ((t.links ? t.links.length : 0) !== 1 ? 's' : '') + '</span>' +
                            '<span>' + (t.attachment_count || 0) + ' attachment' + ((t.attachment_count || 0) !== 1 ? 's' : '') + '</span>' +
                            (t.latest_date ? '<span>' + formatDate(t.latest_date) + '</span>' : '') +
                        '</div>' +
                    '</div>' +
                    '<div class="thread-badges">' +
                        '<span class="badge-tag badge-category">' + escapeHtml(t.category || 'general') + '</span>' +
                        (t.features && t.features.has_deadline ? '<span class="badge-tag badge-deadline">Deadline</span>' : '') +
                        (t.features && t.features.has_action ? '<span class="badge-tag badge-action">Action</span>' : '') +
                        (t.attachment_count ? '<span class="badge-tag badge-attachment">Attachment</span>' : '') +
                        (t.links && t.links.length ? '<span class="badge-tag badge-link">Links</span>' : '') +
                        (t.ai ? '<span class="badge-tag badge-ai">AI</span>' : '') +
                    '</div>' +
                    '<span class="thread-toggle">▼</span>' +
                '</div>' +
                '<div class="thread-body" id="body-' + i + '">' +
                    '<div class="thread-detail">' +
                        '<div class="detail-row">' +
                            '<span class="detail-label">Thread ID</span>' +
                            '<span class="detail-value">' + escapeHtml(t.thread_id) + '</span>' +
                        '</div>' +
                        '<div class="detail-row">' +
                            '<span class="detail-label">Senders</span>' +
                            '<span class="detail-value">' + escapeHtml((t.senders || []).join(', ')) + '</span>' +
                        '</div>' +
                        '<div class="detail-row">' +
                            '<span class="detail-label">Category</span>' +
                            '<span class="detail-value">' + escapeHtml(t.category) + ' (' + ((t.category_confidence || 0) * 100).toFixed(0) + '%)</span>' +
                        '</div>' +
                        (t.latest_date ? (
                            '<div class="detail-row">' +
                                '<span class="detail-label">Latest date</span>' +
                                '<span class="detail-value">' + formatDate(t.latest_date) + '</span>' +
                            '</div>'
                        ) : '') +
                        (t.features && t.features.has_deadline ? (
                            '<div class="detail-row">' +
                                '<span class="detail-label">Deadlines</span>' +
                                '<span class="detail-value">' + (t.dates_found ? t.dates_found.filter(function(d) { return d.kind === 'deadline'; }).map(function(d) { return escapeHtml(d.raw_text); }).join(', ') : '—') + '</span>' +
                            '</div>'
                        ) : '') +
                        (t.actions && t.actions.length ? (
                            '<div class="detail-row">' +
                                '<span class="detail-label">Actions</span>' +
                                '<span class="detail-value">' + t.actions.map(function(a) { return escapeHtml(a.phrase || a.verb); }).join(', ') + '</span>' +
                            '</div>'
                        ) : '') +
                        (t.links && t.links.length ? (
                            '<div class="detail-row">' +
                                '<span class="detail-label">Links</span>' +
                                '<div class="detail-value links-list">' +
                                    t.links.map(function(l) {
                                        return (
                                            '<div class="link-item">' +
                                                '<span class="link-kind">' + escapeHtml(l.kind) + '</span>' +
                                                '<a href="' + escapeHtml(l.url) + '" target="_blank" rel="noopener">' + escapeHtml(l.url) + '</a>' +
                                                (l.is_tracking ? '<span style="color:#e65100;font-size:0.7rem;">⚠ tracking</span>' : '') +
                                            '</div>'
                                        );
                                    }).join('') +
                                '</div>' +
                            '</div>'
                        ) : '') +
                        (t.ai ? (
                            '<div class="ai-section">' +
                                '<div class="ai-label">🤖 AI Enrichment (' + escapeHtml(t.ai.model) + ')</div>' +
                                '<div class="detail-row">' +
                                    '<span class="detail-label">Sentiment</span>' +
                                    '<span class="detail-value">' + escapeHtml(t.ai.sentiment) + '</span>' +
                                '</div>' +
                                '<div class="detail-row">' +
                                    '<span class="detail-label">Urgency</span>' +
                                    '<span class="detail-value">' + escapeHtml(t.ai.urgency) + '</span>' +
                                '</div>' +
                                '<div class="detail-row">' +
                                    '<span class="detail-label">Summary</span>' +
                                    '<span class="detail-value">' + escapeHtml(t.ai.summary) + '</span>' +
                                '</div>' +
                                '<div class="detail-row">' +
                                    '<span class="detail-label">Action required</span>' +
                                    '<span class="detail-value">' + (t.ai.action_required === true ? 'Yes' : t.ai.action_required === false ? 'No' : 'Unknown') + '</span>' +
                                '</div>' +
                                (t.ai.topics && t.ai.topics.length ? (
                                    '<div class="ai-tags">' +
                                        t.ai.topics.map(function(top) { return '<span class="ai-tag">' + escapeHtml(top) + '</span>'; }).join('') +
                                    '</div>'
                                ) : '') +
                            '</div>'
                        ) : '') +
                        '<div class="detail-row">' +
                            '<span class="detail-label">Body preview</span>' +
                            '<span class="detail-value" style="white-space: pre-wrap; font-family: monospace; font-size: 0.75rem; max-height: 200px; overflow: auto;">' + escapeHtml((t.body || '').slice(0, 3000)) + (t.body && t.body.length > 3000 ? '...' : '') + '</span>' +
                        '</div>' +
                    '</div>' +
                '</div>' +
            '</div>'
        );
    }).join('');

}

function filterThreads() {
    var query = document.getElementById('search').value.toLowerCase();
    var category = document.getElementById('category-filter').value;
    var deadlineOnly = document.getElementById('filter-deadline').checked;
    var actionOnly = document.getElementById('filter-action').checked;
    var attachmentOnly = document.getElementById('filter-attachment').checked;
    var linkOnly = document.getElementById('filter-link').checked;

    var filtered = threadData.filter(function(t) {
        if (query) {
            var haystack = (t.subject + ' ' + t.body + ' ' + (t.senders || []).join(' ') + ' ' + (t.links || []).map(function(l) { return l.url; }).join(' ')).toLowerCase();
            if (haystack.indexOf(query) === -1) return false;
        }
        if (category && t.category !== category) return false;
        if (deadlineOnly && !(t.features && t.features.has_deadline)) return false;
        if (actionOnly && !(t.features && t.features.has_action)) return false;
        if (attachmentOnly && !t.attachment_count) return false;
        if (linkOnly && !(t.links && t.links.length)) return false;
        return true;
    });

    renderThreads(filtered);
}

function toggleThread(index) {
    var body = document.getElementById('body-' + index);
    var toggle = body.previousElementSibling.querySelector('.thread-toggle');
    if (body.classList.toggle('open')) {
        toggle.textContent = '▲';
    } else {
        toggle.textContent = '▼';
    }
}

// Initialize
document.getElementById('search').addEventListener('input', filterThreads);
document.getElementById('category-filter').addEventListener('change', filterThreads);
document.getElementById('filter-deadline').addEventListener('change', filterThreads);
document.getElementById('filter-action').addEventListener('change', filterThreads);
document.getElementById('filter-attachment').addEventListener('change', filterThreads);
document.getElementById('filter-link').addEventListener('change', filterThreads);

renderThreads(threadData);
"""


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>June Mail Dashboard</title>
<style>
{css}
</style>
</head>
<body>
<div class="container">
    <header>
        <h1>June Mail Dashboard</h1>
        <div class="meta">
            Generated: {generated_at} | Threads: {thread_count} | Messages: {message_count}
        </div>
    </header>

    <div class="toolbar">
        <input type="text" id="search" placeholder="Search threads..." autocomplete="off">
        <select id="category-filter">
            <option value="">All categories</option>
            {category_options}
        </select>
        <label><input type="checkbox" id="filter-deadline"> Deadlines only</label>
        <label><input type="checkbox" id="filter-action"> Actions only</label>
        <label><input type="checkbox" id="filter-attachment"> Attachments only</label>
        <label><input type="checkbox" id="filter-link"> Links only</label>
        <span id="count-badge" class="badge"></span>
    </div>

    <div id="threads"></div>
</div>

<script>
{js}
</script>
</body>
</html>
"""


def build_dashboard_html(threads, generated_at=None, max_results=None):
    """Generate the complete HTML string for the dashboard."""
    if generated_at is None:
        generated_at = datetime.now().isoformat()

    # Extract unique categories
    categories = sorted(set(t.category for t in threads if t.category))
    category_options = ''.join('<option value="{0}">{0}</option>'.format(c) for c in categories)

    # Serialize threads to JSON for embedding
    threads_json = json.dumps([t.to_dict() for t in threads])

    # First, replace placeholders in JS template
    js_with_data = JS.replace('{threads_json}', threads_json)

    return HTML_TEMPLATE.format(
        css=CSS,
        js=js_with_data,
        generated_at=format_datetime(generated_at),
        thread_count=len(threads),
        message_count=sum(t.message_count for t in threads),
        category_options=category_options,
    )


def format_datetime(iso_str):
    """Format ISO datetime for display."""
    try:
        dt = datetime.fromisoformat(iso_str.replace('Z', '+00:00'))
        return dt.strftime('%Y-%m-%d %H:%M:%S')
    except Exception:
        return iso_str


def write_dashboard(threads, output_path=DEFAULT_DASHBOARD, generated_at=None, max_results=None):
    """
    Write dashboard HTML file.

    The file is self-contained (CSS + JS embedded) and can be opened
    directly in a browser.
    """
    directory = os.path.dirname(output_path)
    if directory:
        os.makedirs(directory, exist_ok=True)

    html = build_dashboard_html(threads, generated_at, max_results)

    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html)

    return output_path


def load_threads_from_json(json_path):
    """Load ThreadRecords from a JSON output file."""
    with open(json_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    return data.get('threads', [])


def generate_from_file(json_path=DEFAULT_OUTPUT, output_path=DEFAULT_DASHBOARD):
    """
    Convenience: read JSON output, write dashboard HTML.

    Returns the path to the written HTML file.
    """
    if not os.path.exists(json_path):
        raise FileNotFoundError("JSON output not found: {0}".format(json_path))

    data = load_threads_from_json(json_path)

    # We need to convert the plain dicts back to objects with .to_dict()
    # For simplicity, just pass the raw dicts and adapt build_dashboard_html
    # to work with plain dicts.
    class DictThread:
        def __init__(self, d):
            self.__dict__.update(d)
        def to_dict(self):
            return self.__dict__

    threads = [DictThread(t) for t in data]
    generated_at = data[0].get('generated_at') if data else None
    max_results = data[0].get('message_limit') if data else None

    return write_dashboard(threads, output_path, generated_at, max_results)