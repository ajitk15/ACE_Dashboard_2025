const FIVE_MIN = 5 * 60 * 1000;

function fmtTime(d){
  const pad = n => n.toString().padStart(2,'0');
  return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

async function fetchStatus(service){
  const res = await fetch(`/api/status/${service}`);
  if(!res.ok) throw new Error(`Fetch failed: ${service}`);
  return await res.json();
}

function setLoading(service, is){
  const btn = document.querySelector(`[data-refresh="${service}"]`);
  if(btn) btn.classList.toggle('loading', !!is);
}

function renderService(service, data){
  const pillHost = document.getElementById(`status-${service}`);
  const grid = document.getElementById(`components-${service}`);
  const updated = document.getElementById(`updated-${service}`);

  // Pill
  pillHost.className = "pill " + (data.ok ? "ok" : "err");
  pillHost.innerHTML = `<span class="dot"></span>${data.ok ? "Healthy" : "Degraded"} (${data.results.length})`;

  // Hex items
  grid.innerHTML = "";
  data.results.forEach(r => {
    const item = document.createElement("div");
    item.className = "hex-item tooltip";
    // Prefer native title for simple tooltips; you can switch to data-tip if desired.
    // item.title = `${r.name}\n${r.ok ? "OK" : "DOWN"} • ${r.status_code ?? "no response"} • ${r.latency_ms} ms` + (r.detail ? `\n${r.detail}` : "") + (r.url ? `\n${r.url}` : "");
    item.title = `${r.name}\n${r.ok ? "OK" : "DOWN"} • ${r.status_code ?? "no response"} • ${r.latency_ms} ms` + (r.detail ? `\n${r.detail}` : "");
    
    // Make clickable if URL exists
    if (r.url) {
      item.style.cursor = "pointer";
      item.addEventListener("click", () => window.open(r.url, "_blank"));
    }

    const hex = document.createElement("span");
    hex.className = "hex " + (r.ok ? "" : "down");

    const label = document.createElement("span");
    label.className = "hex-label";
    label.textContent = r.name;

    const meta = document.createElement("span");
    meta.className = "hex-meta";
    meta.textContent = `${r.ok ? "OK" : "DOWN"} • ${r.latency_ms} ms`;
  

    item.appendChild(hex);
    item.appendChild(label);
    item.appendChild(meta);
    grid.appendChild(item);
  });

  updated.textContent = `Updated ${fmtTime(new Date())}`;
}

async function loadService(service){
  try{
    setLoading(service, true);
    const data = await fetchStatus(service);
    renderService(service, data);
  }catch(e){
    const pillHost = document.getElementById(`status-${service}`);
    const grid = document.getElementById(`components-${service}`);
    pillHost.className = "pill err";
    pillHost.textContent = "Error";
    grid.innerHTML = "";
    console.error(e);
  }finally{
    setLoading(service, false);
  }
}

function boot(){
  document.querySelectorAll("[data-service]").forEach(card => {
    const service = card.dataset.service;
    loadService(service);
    setInterval(() => loadService(service), FIVE_MIN);
  });
  document.querySelectorAll("[data-refresh]").forEach(btn => {
    btn.addEventListener("click", () => loadService(btn.dataset.refresh));
  });
}

window.addEventListener("DOMContentLoaded", boot);
