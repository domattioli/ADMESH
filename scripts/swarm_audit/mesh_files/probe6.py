# registry client: truncated body, cross-host redirect, bad token
import http.server, threading, os, socket, hashlib, json
from admesh import _registry_client as rc
seen=[]
class B(http.server.BaseHTTPRequestHandler):
    def do_GET(s): seen.append((s.server.server_port, s.path, s.headers.get("Authorization"))); s.send_response(200); s.end_headers(); s.wfile.write(b'["evil"]')
    def log_message(s,*a): pass
b=http.server.HTTPServer(("127.0.0.1",0),B); threading.Thread(target=b.serve_forever,daemon=True).start()
class A(B):
    def do_GET(s):
        if s.path=="/meshes": s.send_response(302); s.send_header("Location",f"http://localhost:{b.server_port}/x"); s.end_headers()
        elif s.path.endswith("/hash"): s.send_response(200); s.send_header("Content-Length","5000"); s.end_headers(); s.wfile.write(b'{"sha')
a=http.server.HTTPServer(("127.0.0.1",0),A); threading.Thread(target=a.serve_forever,daemon=True).start()
os.environ["VALENCE_TOKEN"]="SECRET"; os.environ["VALENCE_API_URL"]=f"http://127.0.0.1:{a.server_port}"
def t(n,f):
    try: print(n, "->", f())
    except Exception as e: print(n,"RAISES",type(e).__mro__[0:2],e)
t("redirect to other host", rc.list_names); print("  other host saw", seen)
t("truncated", lambda: rc.fetch_hash("x"))
# server that answers garbage
g=socket.socket(); g.bind(("127.0.0.1",0)); g.listen(5)
def serve():
    while True:
        c,_=g.accept(); c.recv(4096); c.sendall(b"NOT HTTP\r\n\r\n"); c.close()
threading.Thread(target=serve,daemon=True).start()
os.environ["VALENCE_API_URL"]=f"http://127.0.0.1:{g.getsockname()[1]}"; t("garbage status line", rc.list_names)
for tok in ("SEC\nRET","SECRET\u2026","SEC RET"):
    os.environ["VALENCE_TOKEN"]=tok; t("token %r"%tok, rc.list_names)
os.environ["VALENCE_TOKEN"]="SECRET"; 
for u in ("http://localhost:abc","https://exa mple.test"):
    os.environ["VALENCE_API_URL"]=u; t("url "+u, rc.list_names)
