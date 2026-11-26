AgriCast 🌱 — Farm Weather Advisor (CLI)

AgriCast is a command-line tool that turns the 5-day weather forecast into daily farming advice. Farmers decide every day whether to irrigate, spray, plant or protect their fields. A normal forecast says "18°C, 6 mm rain". AgriCast says "Rain expected: no irrigation needed" or "Windy: do not spray pesticides". That saves water, saves spray chemicals that would blow away, and helps prevent crop disease.

Demo video: PASTE_YOUR_YOUTUBE_LINK_HERE
Live (via load balancer): https://www.63don.tech/?city=Kigali
Terminal: curl "https://www.63don.tech/?city=Kigali&sort=rain"

Features
Feature	How
Search any city or district	python3 agricast.py Musanze
Sort days by date, rain, temp, wind	--sort rain
Filter days: all, rainy, dry, field (good field-work days)	--filter field
Interactive menu (search, sort, filter, refresh)	python3 agricast.py
Rain bar chart in the table (# = 1 mm)	automatic
Farming advice per day (irrigation, spraying, heat, fungal disease)	automatic
Caching — each city is cached for 10 min, saving API calls	automatic
Error handling — invalid key, unknown city, rate limit, no internet, bad response, bad input	clear messages, no crashes
Input validation — city names are checked with a strict pattern (blocks injection)	automatic
HTTP mode for servers and the load balancer (plain text, no website)	--serve 8080
Advice rules
Condition (daily)	Advice
Rain ≥ 10 mm	Heavy rain: skip irrigation, clear drainage
Rain ≥ 2 mm	Rain expected: no irrigation needed
Wind ≥ 8 m/s	Windy: do not spray pesticides
Max temp ≥ 32°C	Hot: irrigate early morning or evening
Humidity ≥ 85%	Humid: watch crops for fungal disease
Otherwise	Good day for planting and field work
Run locally

Requirements: Python 3.8+ only. No packages to install (standard library only).

bash
git clone https://github.com/63DON/agricast.git
cd agricast
cp .env.example .env          # then put your key in .env
python3 agricast.py           # interactive menu
python3 agricast.py Kigali --sort rain --filter dry   # one command
python3 agricast.py --help

Get a free API key at https://home.openweathermap.org/users/sign_up (a new key can take up to 2 hours to activate).

API key security
The key is read from .env (or an environment variable), never written in the code.
.env is listed in .gitignore, so it is never pushed to GitHub. Only .env.example (no real key) is in the repo.
The key is never printed in output or error messages.
Deployment (Web01, Web02, Lb01)
1. On both Web01 and Web02
bash
sudo apt update && sudo apt install -y python3 git
cd /opt && sudo git clone https://github.com/63DON/agricast.git
cd agricast && echo "OWM_API_KEY=your_key_here" | sudo tee .env
sudo chown ubuntu:ubuntu .env && sudo chmod 600 .env

Run it as a service that restarts automatically, /etc/systemd/system/agricast.service:

ini
[Unit]
Description=AgriCast service
After=network.target

[Service]
WorkingDirectory=/opt/agricast
ExecStart=/usr/bin/python3 /opt/agricast/agricast.py --serve 8080
Restart=always

[Install]
WantedBy=multi-user.target
bash
sudo systemctl daemon-reload && sudo systemctl enable --now agricast
sudo ufw allow 8080/tcp
curl "http://localhost:8080/?city=Kigali"     # test each server directly
2. On Lb01 — HAProxy round-robin

Lb01 already runs HAProxy with HTTPS for www.63don.tech (port 80 redirects to 443). I pointed its backend at AgriCast on port 8080 and added a health check. The backend in /etc/haproxy/haproxy.cfg:

backend www-backend
    balance roundrobin
    option httpchk GET /health
    server 7249-web-01 18.171.162.201:8080 check
    server 7249-web-02 18.171.158.134:8080 check
bash
sudo haproxy -c -f /etc/haproxy/haproxy.cfg && sudo systemctl restart haproxy
balance roundrobin sends requests to Web01 and Web02 in turn.
option httpchk GET /health checks both servers. If one goes down, all traffic goes to the other one.
3. Test the load balancer
bash
curl "https://www.63don.tech/?city=Kigali&sort=rain&filter=dry"
for i in 1 2 3 4; do curl -si "https://www.63don.tech/health" | grep -i x-served-by; done

Expected: X-Served-By changes between 7249-web-01 and 7249-web-02. The last line of every report also shows which server answered.

HTTP options: /?city=<name>&sort=date|rain|temp|wind&filter=all|rainy|dry|field, and /health.

Server	Role	Address
7249-web-01	App server	18.171.162.201:8080
7249-web-02	App server	18.171.158.134:8080
7249-lb-01	HAProxy load balancer	3.8.49.170 / www.63don.tech
Challenges and how I solved them
A CLI cannot be load balanced by itself. I added a --serve mode that returns the same text report over HTTP, so the load balancer can share traffic between the two servers. Users still get a terminal-style experience with curl.
The API returns 40 three-hour slots, not days. I grouped the slots by date and calculated min/max temperature, total rain, average humidity and max wind for each day.
Keeping the API key secret on GitHub. I used a .env file that is excluded with .gitignore, plus a .env.example template.
Permission and code errors on the server. The .env file created with sudo belonged to root, so I changed its owner to ubuntu. Testing on the server also exposed indentation and typo errors, which I fixed and redeployed with git pull.
Rate limits on the free plan. I added a 10-minute cache per city, so repeated searches do not use the API again.
Credits
Weather data: OpenWeatherMap 5-day / 3-hour Forecast API by OpenWeather Ltd. (API docs)
Load balancer: HAProxy (docs)
Language: Python 3 standard library (urllib, json, http.server, argparse)