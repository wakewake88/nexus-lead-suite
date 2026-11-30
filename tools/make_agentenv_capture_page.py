import pathlib

src = pathlib.Path('frontend/screens/04_farm_automation.html')
dst = pathlib.Path('frontend/screens/_agentenv/04_farm_automation.html')
dst.parent.mkdir(parents=True, exist_ok=True)
text = src.read_text(encoding='utf-8')
before = text
text = text.replace('var API = SCHEME + "://" + HOST + ":8003";', 'var API = location.origin;')
text = text.replace('var API_ANTI = SCHEME + "://" + HOST + ":8001";', 'var API_ANTI = location.origin;')
text = text.replace('new WebSocket(proto + "://" + HOST + ":8003/ws/v1/live-feed")', 'new WebSocket(proto + "://" + location.host + "/ws/v1/live-feed")')
assert text != before
dst.write_text(text, encoding='utf-8', newline='\n')
print('wrote', dst, len(text))
print('API same-origin:', 'var API = location.origin;' in text)
print('WS same-origin:', '/ws/v1/live-feed' in text and 'location.host' in text)
