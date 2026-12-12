const STATE_STYLES = {
  healthy: "bg-emerald-500/20 text-emerald-400 border border-emerald-500/30",
  resting: "bg-amber-500/20 text-amber-300 border border-amber-500/30",
  disabled: "bg-red-500/20 text-red-400 border border-red-500/30",
};

function successRate(proxy) {
  if (!proxy.requests) return "–";
  return `${Math.round((proxy.successes / proxy.requests) * 100)}%`;
}

function latency(proxy) {
  if (proxy.avg_latency_ms == null) return "–";
  return `${(proxy.avg_latency_ms / 1000).toFixed(1)} s`;
}

export default function ProxyPoolPanel({ pool }) {
  const hasRun = Boolean(pool?.run_id);

  return (
    <div className="bg-slate-900/90 border border-slate-800 rounded-2xl overflow-hidden">
      <div className="p-5 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-bold text-white text-sm">Proxy Pool</h3>
          <p className="text-xs text-slate-400 mt-1">
            {hasRun
              ? `Proxy rotation: ON · ${pool.total} proxies · ${pool.healthy} healthy at the end of run #${pool.run_id} (${pool.spider_name})`
              : "No crawl has gone through the proxy pool yet."}
          </p>
        </div>
        {hasRun ? (
          <span className="text-xs text-slate-400">
            {pool.proxied_runs_last_7_days} proxied runs in 7 days
            {pool.finished_at ? ` · finished ${new Date(pool.finished_at).toLocaleString()}` : ""}
          </span>
        ) : null}
      </div>

      {hasRun ? (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 p-5 text-xs">
            <div>
              <span className="text-slate-400 block">Requests</span>
              <span className="font-bold text-white text-sm">{pool.requests}</span>
            </div>
            <div>
              <span className="text-slate-400 block">Succeeded</span>
              <span className="font-bold text-emerald-400 text-sm">{pool.successes}</span>
            </div>
            <div>
              <span className="text-slate-400 block">Blocked by a store (rotated)</span>
              <span className="font-bold text-amber-300 text-sm">{pool.blocks}</span>
            </div>
            <div>
              <span className="text-slate-400 block">Proxy errors (rotated)</span>
              <span className="font-bold text-red-400 text-sm">{pool.failures}</span>
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs text-slate-300">
              <thead className="bg-slate-950 text-slate-400 uppercase tracking-wider text-[10px]">
                <tr>
                  <th className="p-3.5">Proxy</th>
                  <th className="p-3.5">Exit address</th>
                  <th className="p-3.5">State</th>
                  <th className="p-3.5">Requests</th>
                  <th className="p-3.5">Success</th>
                  <th className="p-3.5">Blocks</th>
                  <th className="p-3.5">Errors</th>
                  <th className="p-3.5">Avg latency</th>
                  <th className="p-3.5">Resting for</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono">
                {pool.proxies.map((proxy) => (
                  <tr key={proxy.id} className="hover:bg-slate-800/40 transition">
                    <td className="p-3.5 font-bold text-white">{proxy.id}</td>
                    <td className="p-3.5 text-slate-300">{proxy.proxy}</td>
                    <td className="p-3.5">
                      <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${STATE_STYLES[proxy.state] || ""}`}>
                        {proxy.state}
                      </span>
                    </td>
                    <td className="p-3.5 text-white">{proxy.requests}</td>
                    <td className="p-3.5">{successRate(proxy)}</td>
                    <td className="p-3.5 text-amber-300">{proxy.blocks}</td>
                    <td className="p-3.5 text-red-400">{proxy.failures}</td>
                    <td className="p-3.5">{latency(proxy)}</td>
                    <td className="p-3.5 text-slate-400">
                      {proxy.blocked_stores?.length ? proxy.blocked_stores.join(", ") : "–"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : null}
    </div>
  );
}
