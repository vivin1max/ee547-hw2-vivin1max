from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs
import json
import re
import sys
import os
import datetime
from collections import Counter

# Load data at startup
papers = []
papers_dict = {}
total_words = 0
unique_words = 0
top_10 = []
category_dist = {}

data_dir = 'sample_data' if os.path.exists('sample_data') else '.'

try:
    with open(os.path.join(data_dir, 'papers.json'), 'r') as f:
        papers = json.load(f)
    papers_dict = {p['arxiv_id']: p for p in papers}

    # Compute corpus stats from papers
    all_words = []
    category_dist = {}
    for p in papers:
        for cat in p.get('categories', []):
            category_dist[cat] = category_dist.get(cat, 0) + 1
        abstract = p.get('abstract', '')
        words = re.findall(r'\b\w+\b', abstract.lower())
        all_words.extend(words)
    word_freq = Counter(all_words)
    total_words = len(all_words)
    unique_words = len(word_freq)
    top_10 = word_freq.most_common(10)
except FileNotFoundError:
    print("Warning: papers.json not found. Starting with empty data.", flush=True)
except json.JSONDecodeError:
    print("Warning: Invalid JSON in papers.json. Starting with empty data.", flush=True)

class ArxivHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query_params = parse_qs(parsed.query)
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_path = self.path if '?' not in self.path else self.path.split('?')[0] + '?' + '&'.join([f"{k}={v[0]}" for k,v in query_params.items()])

        try:
            if path == "/papers":
                data = [
                    {
                        "arxiv_id": p['arxiv_id'],
                        "title": p['title'],
                        "authors": p['authors'],
                        "categories": p['categories']
                    } for p in papers
                ]
                self.send_json(200, data)
                print(f"[{now}] GET /papers - 200 OK ({len(data)} results)", flush=True)
            elif path.startswith("/papers/"):
                arxiv_id = path[8:]  
                p = papers_dict.get(arxiv_id)
                if p:
                    data = {
                        "arxiv_id": p['arxiv_id'],
                        "title": p['title'],
                        "authors": p['authors'],
                        "abstract": p['abstract'],
                        "categories": p['categories'],
                        "published": p['published'],
                        "abstract_stats": p['abstract_stats']
                    }
                    self.send_json(200, data)
                    print(f"[{now}] GET {path} - 200 OK", flush=True)
                else:
                    error_data = {"error": f"Paper with ID '{arxiv_id}' not found"}
                    self.send_json(404, error_data)
                    print(f"[{now}] GET {path} - 404 Not Found", flush=True)
            elif path == "/search":
                q = query_params.get("q", [""])[0].strip()
                if not q:
                    error_data = {"error": "Missing query parameter 'q'"}
                    self.send_json(400, error_data)
                    print(f"[{now}] GET /search - 400 Bad Request", flush=True)
                else:
                    results = self.search_papers(q)
                    data = {"query": q, "results": results}
                    self.send_json(200, data)
                    print(f"[{now}] GET /search?q={q} - 200 OK ({len(results)} results)", flush=True)
            elif path == "/stats":
                data = {
                    "total_papers": len(papers),
                    "total_words": total_words,
                    "unique_words": unique_words,
                    "top_10_words": [{"word": w, "frequency": f} for w, f in top_10],
                    "category_distribution": category_dist
                }
                self.send_json(200, data)
                print(f"[{now}] GET /stats - 200 OK", flush=True)
            else:
                error_data = {"error": "Endpoint not found"}
                self.send_json(404, error_data)
                print(f"[{now}] GET {path} - 404 Not Found", flush=True)
        except Exception as e:
            error_data = {"error": f"Internal server error: {str(e)}"}
            self.send_json(500, error_data)
            print(f"[{now}] GET {self.path} - 500 Internal Server Error", flush=True)

    def send_json(self, code, data):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def search_papers(self, query):
        terms = re.findall(r'\b\w+\b', query.lower())
        results = []
        for p in papers:
            title_lower = p['title'].lower()
            abs_lower = p['abstract'].lower()
            title_words = re.findall(r'\b\w+\b', title_lower)
            abs_words = re.findall(r'\b\w+\b', abs_lower)
            title_counter = Counter(title_words)
            abs_counter = Counter(abs_words)
            score = 0
            matches = set()
            all_terms_found = True
            for term in terms:
                t_count = title_counter[term]
                a_count = abs_counter[term]
                term_score = t_count + a_count
                if term_score == 0:
                    all_terms_found = False
                    break
                score += term_score
                if t_count > 0:
                    matches.add("title")
                if a_count > 0:
                    matches.add("abstract")
            if all_terms_found and score > 0:
                results.append({
                    "arxiv_id": p['arxiv_id'],
                    "title": p['title'],
                    "match_score": score,
                    "matches_in": list(matches)
                })
        results.sort(key=lambda x: x['match_score'], reverse=True)
        return results

    def log_message(self, format, *args):
        # Suppress default HTTP logging
        return

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    server_address = ('', port)
    httpd = HTTPServer(server_address, ArxivHandler)
    print(f"Starting ArXiv API server on port {port}", flush=True)
    print("""
Available endpoints:
  GET /papers
  GET /papers/{arxiv_id}
  GET /search?q={query}
  GET /stats
""", flush=True)
    httpd.serve_forever()
