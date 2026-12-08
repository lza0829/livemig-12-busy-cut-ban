import React, { useCallback, useEffect, useMemo, useState } from "react";

const STAGES = [
  { id: "迁程眉", hint: "开程与客机入档" },
  { id: "客机档", hint: "源侧客机名册" },
  { id: "预拷流水", hint: "首轮页流入轨" },
  { id: "脏页环", hint: "迭代追赶到收敛" },
  { id: "切轨窗", hint: "短窗停机切轨" },
  { id: "认领席", hint: "对端起卷认领" },
  { id: "页差帘", hint: "源对端页账" },
  { id: "迁成核", hint: "四位同票核对" },
  { id: "忙点拒切", hint: "忙点未清禁止切轨 · 忙拒证 / 半写 / 双窗对撞" },
];

async function api(path, opts) {
  const r = await fetch(`/api${path}`, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  return r.json();
}

function say(path, r) {
  if (!r) return { text: "无应答", bad: true };
  if (r.ok === false && r.err) return { text: r.err, bad: true };
  if (path === "/迁面卸净") return { text: `迁面已卸净 · 世代 ${r.迁面世代 ?? "—"}` };
  if (path === "/纳入客机") return { text: r.msg || `已纳入客机 ${r.纳入 ?? ""}`.trim() };
  if (path === "/开迁程") return { text: `迁程 ${r.程号} 已开 · 预拷 ${r.流水号}` };
  if (path === "/追赶一轮") {
    return {
      text: `第 ${r.迭代} 轮 · 脏页 ${r.脏页数} · ${r.收敛 === "是" ? "已收敛" : "未收敛"}`,
    };
  }
  if (path === "/开窗切轨") return { text: `切轨窗 ${r.窗号} 已合 · 停机 ${r.停机毫秒} ms` };
  if (path === "/对端认领起卷") {
    const pass = r.迁成核?.通过;
    return {
      text: `认领 ${r.席号} · 卷 ${r.对端卷号} · ${pass ? "迁成核通过" : "迁成核未齐"}`,
      bad: !pass,
    };
  }
  if (path === "/零一主链") {
    const pass = r.迁成核?.通过;
    return {
      text: pass ? `主链跑通 · 程 ${r.迁成核?.程号 || r.开迁?.程号 || ""}` : (r.err || "主链未齐"),
      bad: !pass,
    };
  }
  return { text: "已完成", bad: false };
}

function Sheet({ rows, cols }) {
  if (!rows?.length) return <p className="empty">这一站还没有行</p>;
  return (
    <div className="sheet">
      <table>
        <thead>
          <tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>{cols.map((c) => <td key={c}>{String(row[c] ?? "")}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ---------------------------------------------------------------------------
 * feature 12 · 忙点停机拒切（busy-cut-ban）
 * 五面同框：切轨窗 / 客机档 / 认领席 / 迁程眉（忙拒灯+事件流）/ 迁成核（忙位）
 * 走查按钮对应题面：炒菜按切红 → 打开拒证 → 留半写 → 清收口 → 松忙再切绿
 *                  → 抽证强切红 → 双窗真线程对撞
 * ------------------------------------------------------------------------- */

const 机甲 = "机甲";

function 灯卡({ 机号, 灯 }) {
  const 亮 = 灯?.灯 === "亮";
  return (
    <div className={`lamp-card ${亮 ? "on" : "off"}`}>
      <div className="lamp-head">
        <span className={`lamp-dot ${亮 ? "lit" : ""}`} />
        <strong>{机号}</strong>
        <span className={`badge ${亮 ? "bad" : "ok"}`}>{灯?.灯 ?? "—"}</span>
      </div>
      <dl className="lamp-meta">
        <div><dt>真值拍法</dt><dd>{灯?.真值 ?? "—"}</dd></div>
        <div><dt>真忙</dt><dd className={灯?.真忙 ? "fail" : "pass"}>{灯?.真忙 ? "是" : "否"}</dd></div>
        <div><dt>拧花</dt><dd className={灯?.拧花 ? "fail" : "pass"}>{灯?.拧花 ? "是（busy_cut_torn）" : "否"}</dd></div>
        <div><dt>热探针</dt><dd>{灯?.热探针 || "—"}</dd></div>
        <div><dt>忙点世代</dt><dd>{灯?.忙点世代 ?? "—"}</dd></div>
        <div><dt>有效拒证</dt><dd>{灯?.有效证号 ?? "无"}</dd></div>
        <div><dt>已放行切权</dt><dd className={灯?.已放行 ? "pass" : ""}>{灯?.已放行 ? "是" : "否"}</dd></div>
        <div><dt>经历拒切</dt><dd>{灯?.曾拒 ? "是（留痕记忆）" : "否"}</dd></div>
      </dl>
    </div>
  );
}

function 忙位卡({ 机号, 位 }) {
  const 占 = 位?.忙位 === "占";
  return (
    <div className={`nuc-card ${占 ? "hot" : "cold"}`}>
      <div className="lamp-head">
        <strong>{机号}</strong>
        <span className={`badge ${占 ? "bad" : "ok"}`}>忙位{位?.忙位 ?? "—"}</span>
        <span className={`badge ${位?.通过 ? "ok" : "bad"}`}>{位?.通过 ? "核通过" : "核不通过"}</span>
      </div>
      <p className="nuc-reason">{位?.原因 || (占 ? "灶火未关，忙位必须占着" : "两拍一致闲，忙位归空")}</p>
    </div>
  );
}

function BusyPanel() {
  const [snap, setSnap] = useState(null);
  const [note, setNote] = useState({ text: "忙切面加载中…", bad: false });
  const [opened, setOpened] = useState(null);
  const [drill, setDrill] = useState(null);
  const [acting, setActing] = useState(false);

  const load = useCallback(async () => {
    try {
      const d = await api("/忙切/态");
      setSnap(d);
    } catch (e) {
      setNote({ text: `忙切面读取失败：${e.message}`, bad: true });
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const run = useCallback(async (label, path, body, 排版) => {
    setActing(true);
    try {
      const r = await api(path, {
        method: "POST",
        body: body ? JSON.stringify(body) : undefined,
      });
      setNote(排版 ? 排版(r) : { text: `${label}完成`, bad: false });
      if (path === "/忙切/双窗对撞") setDrill(r);
      await load();
      return r;
    } catch (e) {
      setNote({ text: `${label}失败：${e.message}`, bad: true });
      return null;
    } finally {
      setActing(false);
    }
  }, [load]);

  const 最新有效证 = useCallback(() => {
    const cs = (snap?.忙拒证 || []).filter((c) => c.机号 === 机甲 && c.态 === "有效");
    return cs.length ? cs[cs.length - 1] : null;
  }, [snap]);

  const 重置并播局 = async () => {
    setActing(true);
    try {
      await api("/忙切/重置", { method: "POST" });
      const r = await api("/忙切/播种场景", { method: "POST" });
      setDrill(null);
      setOpened(null);
      setNote({
        text: `已重置并重播炒菜局：${(r.播种 || []).map((s) => `${s.机号}=${s.探针码}第${s.世代}代${s.忙态}`).join("；")}`,
        bad: false,
      });
      await load();
    } catch (e) {
      setNote({ text: `重置/播种失败：${e.message}`, bad: true });
    } finally {
      setActing(false);
    }
  };

  const 打开证 = async (证号) => {
    const r = await run("打开拒证", "/忙切/开证", { 拒切证号: 证号 }, (r) => ({
      text: r.证
        ? `打开拒证 ${r.证.拒切证号} · 三列（${r.证.拒切证号}, ${r.证.忙点世代}, ${r.证.机号}）· 探针码 ${r.证.探针码} · 态 ${r.证.态}`
        : "拒证不存在",
      bad: !r.证,
    }));
    if (r?.证) setOpened(r.证);
  };

  if (!snap) return <p className="empty">忙切面加载中…</p>;

  const lamps = Object.entries(snap.忙拒灯 || {});
  const 核位 = snap.迁成核?.忙位 || {};
  const certs = snap.忙拒证 || [];
  const windows = snap.切轨窗 || [];
  const seats = snap.认领席 || [];
  const probes = snap.库_忙点探针?.length ? snap.库_忙点探针 : (snap.客机档 || []);
  const events = snap.库_忙切事件 || [];
  const issues = snap.体检 || [];
  const 最新证 = 最新有效证();

  const 判词说明 = (r) => ({
    text: r.ok
      ? `✅ 放行 busy_cut_ok · 窗 ${r.窗号}（合）· 待接席 ${r.席号 ?? "—"} · 证 ${r.拒切证号 ?? "无"}`
      : `⛔ 拒切 ${r.码}（${r.态}）· ${r.原因}`,
    bad: !r.ok,
  });

  const drillRows = (drill?.报告 || []).map((r) => ({
    轮: r.轮,
    机号: r.机号,
    真实线程: (r.线程 || []).join(" / "),
    A码: r.A码,
    B码: r.B码,
    A窗: r.A绿 ? "绿" : "闭",
    B窗: r.B绿 ? "绿" : "闭",
    失败闭窗: (r.失败闭窗 || []).join(","),
    体检违规: (r.体检违规 || []).length,
  }));

  return (
    <div className="busy-panel">
      <p className={`flash busy-note${note.bad ? " bad" : ""}`}>{note.text}</p>

      <div className="ops busy-ops">
        <button disabled={acting} onClick={重置并播局}>↺ 重置并播炒菜局</button>
        <button disabled={acting} onClick={load}>刷新五面</button>
        <span className="ops-sep" />
        <button className="primary" disabled={acting}
          onClick={() => run("按切", "/忙切/按切", { 机号: 机甲, 程号: "程001" }, 判词说明)}>
          ① 菜在锅里·按切（应红）
        </button>
        <button disabled={acting || !最新证} onClick={() => 最新证 && 打开证(最新证.拒切证号)}>
          打开最新拒证{最新证 ? `（${最新证.拒切证号}）` : "（无有效证）"}
        </button>
        <button disabled={acting}
          onClick={() => run("留半写", "/忙切/留半写", { 机号: 机甲 }, (r) => ({
            text: `已留半写：半证 ${r.半证?.拒切证号}（残缺）+ 半写席（占席）；清前体检 ${r.体检?.length ?? 0} 条违规`,
            bad: true,
          }))}>
          留半写（杀进程）
        </button>
        <button disabled={acting}
          onClick={() => run("清半写", "/忙切/清半写", {}, (r) => ({
            text: `半写收口：清证 ${r.清证?.length ?? 0} · 清半写席 ${r.清席?.length ?? 0} · 清无见证待接 ${r.清待接?.length ?? 0} · 干净=${r.干净 ? "是" : "否"}`,
            bad: !r.干净,
          }))}>
          清半写·待接清空
        </button>
        <span className="ops-sep" />
        <button disabled={acting}
          onClick={() => run("松忙", "/忙切/松忙", { 机号: 机甲 }, (r) => ({
            text: `松忙熄火 · 对拍情形=${r.对拍?.情形 ?? "—"} · 拧花=${r.对拍?.拧花 ? "是" : "否"}`,
            bad: !!r.对拍?.拧花,
          }))}>
          ② 松忙（忙点熄灭）
        </button>
        <button className="primary" disabled={acting}
          onClick={() => run("再切", "/忙切/按切", { 机号: 机甲, 程号: "程001" }, 判词说明)}>
          ③ 忙清再切（应绿）
        </button>
        <button disabled={acting || !最新证}
          onClick={() => 最新证 && run("抽证", "/忙切/抽证", { 拒切证号: 最新证.拒切证号 }, (r) => ({
            text: `抽掉拒证 ${r.证?.拒切证号}：${r.证?.态 ?? "不存在"}（留痕，不再有效）`,
            bad: false,
          }))}>
          ④ 抽最新拒证{最新证 ? `（${最新证.拒切证号}）` : ""}
        </button>
        <button className="danger" disabled={acting}
          onClick={() => run("强切", "/忙切/按切", { 机号: 机甲, 程号: "程001", 强切: true }, 判词说明)}>
          ⑤ 抽证后强切（应红）
        </button>
        <span className="ops-sep" />
        <button disabled={acting}
          onClick={() => run("双窗对撞", "/忙切/双窗对撞", { 机号: 机甲, 轮数: 3, 交错半写: true }, (r) => ({
            text: `双窗真线程对撞 ${r.轮数} 轮 · 通过=${r.通过 ? "是（每轮一绿一闭）" : "否"}`,
            bad: !r.通过,
          }))}>
          ⚔ 双窗忙切对撞（3 轮·含交错半写）
        </button>
      </div>

      {/* 迁程眉 · 忙拒灯 */}
      <section className="busy-section">
        <h3>④ 迁程眉 · 忙拒灯（炒菜时必须亮）</h3>
        <div className="lamp-grid">
          {lamps.length ? lamps.map(([机号, 灯]) => <灯卡 key={机号} 机号={机号} 灯={灯} />)
            : <p className="empty">暂无忙点/拒证灯档（先点「重播炒菜局」）</p>}
        </div>
      </section>

      {/* 迁成核 · 忙位 */}
      <section className="busy-section">
        <h3>⑤ 迁成核 · 忙位（灶火没关不许空装已闲；拧花核不通过）</h3>
        <p className={`verdict ${snap.迁成核?.通过 ? "pass" : "fail"}`}>
          总忙位：{snap.迁成核?.总忙位 ?? "—"} · 核{ snap.迁成核?.通过 ? "通过" : "不通过"}
        </p>
        <div className="nuc-grid">
          {Object.entries(核位).map(([机号, 位]) => <忙位卡 key={机号} 机号={机号} 位={位} />)}
        </div>
      </section>

      {/* 体检 */}
      <section className="busy-section">
        <h3>体检（半写占席 / 席无见证 / 证不全 / 忙中放窗）</h3>
        {issues.length === 0 ? (
          <p className="verdict pass">体检零违规：半写不占席，待接只挂有效拒证，忙中无放窗。</p>
        ) : (
          <div className="issue-list">
            {issues.map((v, i) => (
              <div key={i} className="issue-item">
                <span className="badge bad">{v.类型}</span>
                <code>{JSON.stringify(v).slice(0, 220)}</code>
              </div>
            ))}
          </div>
        )}
      </section>

      <div className="busy-grid">
        {/* ① 切轨窗 */}
        <section className="busy-section">
          <h3>① 切轨窗（红拒 / 绿合 / 对撞失败闭）</h3>
          <Sheet rows={windows} cols={["窗号", "机号", "态", "码", "拒切证号"]} />
        </section>

        {/* ② 客机档 */}
        <section className="busy-section">
          <h3>② 客机档 · 忙点探针（探针码与世代分成两栏）</h3>
          <Sheet
            rows={probes}
            cols={probes[0] && "更新时刻" in probes[0]
              ? ["机号", "探针码", "世代", "忙态", "更新时刻"]
              : ["机号", "探针码", "世代", "忙态", "忙"]}
          />
        </section>

        {/* ③ 认领席 */}
        <section className="busy-section">
          <h3>③ 认领席（待接必须挂有效忙拒证；半写不得占席）</h3>
          <Sheet rows={seats} cols={["席号", "机号", "程号", "态", "拒切证号", "探针码", "忙点世代"]} />
        </section>

        {/* 迁程眉事件流 */}
        <section className="busy-section">
          <h3>④ 迁程眉 · 忙切事件流（落库留痕）</h3>
          <Sheet rows={events} cols={["时刻", "动作", "机号", "码", "拒切证号"]} />
        </section>
      </div>

      {/* 忙拒证账：三列按 拒切证号、忙点世代、机号 */}
      <section className="busy-section">
        <h3>忙拒证账 · 三列口径（拒切证号 → 忙点世代 → 机号），探针码随带</h3>
        <div className="sheet">
          <table>
            <thead>
              <tr>
                <th>拒切证号</th><th>忙点世代</th><th>机号</th><th>探针码</th><th>态</th><th>原因</th><th>操作</th>
              </tr>
            </thead>
            <tbody>
              {certs.length === 0 && (
                <tr><td colSpan={7} className="empty">暂无忙拒证（炒菜按切后发證）</td></tr>
              )}
              {certs.map((c) => (
                <tr key={c.拒切证号}>
                  <td><strong>{c.拒切证号}</strong></td>
                  <td>{c.忙点世代}</td>
                  <td>{c.机号}</td>
                  <td>{c.探针码 || <span className="fail">〈缺〉</span>}</td>
                  <td><span className={`badge ${c.态 === "有效" ? "ok" : c.态 === "半写" ? "bad" : "muted"}`}>{c.态}</span></td>
                  <td className="reason-cell">{c.原因}</td>
                  <td><button className="mini" disabled={acting} onClick={() => 打开证(c.拒切证号)}>打开</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {opened && (
          <div className="cert-detail">
            <div className="cert-detail-head">
              <strong>打开拒证 · {opened.拒切证号}</strong>
              <button className="mini" onClick={() => setOpened(null)}>收起</button>
            </div>
            <pre>{JSON.stringify(opened, null, 2)}</pre>
          </div>
        )}
      </section>

      {/* 双窗对撞报告 */}
      {drill && (
        <section className="busy-section">
          <h3>⚔ 双窗忙切对撞报告（真实线程 + Barrier；通过={String(drill.通过)}）</h3>
          <Sheet rows={drillRows} cols={["轮", "机号", "真实线程", "A码", "B码", "A窗", "B窗", "失败闭窗", "体检违规"]} />
        </section>
      )}

      <p className="busy-legend">
        走查剧本：菜在锅里 <b>①按切应红</b>（发忙拒证三列）→ <b>打开拒证</b> → <b>留半写</b>（体检抓脏）→
        <b>清半写</b>（待接清空）→ <b>②松忙</b>（两拍一致闲）→ <b>③再切应绿</b>（合窗+待接挂证+灯灭+忙位空）→
        <b>④抽证</b> → <b>⑤强切应红</b>（忙拒无证强切）。
      </p>
    </div>
  );
}

export default function App() {
  const [stage, setStage] = useState("迁程眉");
  const [data, setData] = useState(null);
  const [flash, setFlash] = useState({ text: "", bad: false });

  const load = useCallback(async () => {
    const d = await api("/总览");
    setData(d);
  }, []);

  useEffect(() => { load(); }, [load]);

  const act = async (path, body) => {
    const r = await api(path, {
      method: "POST",
      body: body ? JSON.stringify(body) : undefined,
    });
    setFlash(say(path, r));
    await load();
  };

  const 核 = data?.迁成核;

  const panel = useMemo(() => {
    if (!data) return <p className="empty">加载中…</p>;
    if (stage === "忙点拒切") {
      return <BusyPanel />;
    }
    if (stage === "迁程眉") {
      return (
        <>
          <div className="ops">
            <button className="primary" onClick={() => act("/迁面卸净")}>迁面卸净</button>
            <button onClick={() => act("/纳入客机")}>纳入客机</button>
            <button onClick={() => act("/开迁程", { 机号: "机甲", 源宿: "宿甲", 对端宿: "宿乙" })}>开迁程</button>
            <button onClick={() => act("/零一主链")}>一键主链</button>
          </div>
          <Sheet rows={data.迁程} cols={["程号", "机号", "源宿", "对端宿", "世代", "态"]} />
        </>
      );
    }
    if (stage === "客机档") {
      return <Sheet rows={data.客机} cols={["机号", "名文", "内存页估", "态"]} />;
    }
    if (stage === "预拷流水") {
      return <Sheet rows={data.预拷} cols={["流水号", "程号", "轮次", "页数", "字节估"]} />;
    }
    if (stage === "脏页环") {
      return (
        <>
          <div className="ops">
            <button className="primary" onClick={() => act("/追赶一轮", {})}>追赶一轮</button>
          </div>
          <Sheet rows={data.脏页} cols={["环号", "程号", "迭代", "脏页数", "收敛"]} />
        </>
      );
    }
    if (stage === "切轨窗") {
      return (
        <>
          <div className="ops">
            <button className="primary" onClick={() => act("/开窗切轨", {})}>开窗切轨</button>
          </div>
          <Sheet rows={data.切轨} cols={["窗号", "程号", "停机毫秒", "态"]} />
        </>
      );
    }
    if (stage === "认领席") {
      return (
        <>
          <div className="ops">
            <button className="primary" onClick={() => act("/对端认领起卷", {})}>对端认领起卷</button>
          </div>
          <Sheet rows={data.认领} cols={["席号", "程号", "对端卷号", "态"]} />
        </>
      );
    }
    if (stage === "页差帘") {
      return <Sheet rows={data.页差} cols={["帘号", "程号", "源页账", "对端页账", "差数"]} />;
    }
    if (stage === "迁成核") {
      return (
        <>
          <p className={`verdict ${核?.通过 ? "pass" : "fail"}`}>
            {核?.通过 ? "核对通过" : `未通过 · ${核?.原因 || "迁程未齐"}`}
          </p>
          <div className="meter">
            {[
              ["预拷已入", 核?.预拷已入],
              ["追赶收敛", 核?.追赶收敛],
              ["切轨已合", 核?.切轨已合],
              ["对端已起", 核?.对端已起],
            ].map(([k, v]) => (
              <div className="cell" key={k}>
                <strong>{k}</strong>
                <span className={v ? "pass" : "fail"}>{v ? "是" : "否"}</span>
              </div>
            ))}
          </div>
        </>
      );
    }
    return null;
  }, [stage, data, 核]);

  return (
    <div className="app">
      <aside className="hero">
        <h1 className="brand">活迁</h1>
        <p className="lead">预拷入轨，脏页追赶，短窗切轨，对端起卷。忙点未清禁止切轨 —— 忙拒证、半写收口、双窗对撞同票可核。</p>
        <nav className="spine" aria-label="迁程站点">
          {STAGES.map((s) => (
            <button
              key={s.id}
              type="button"
              className={s.id === stage ? "active" : ""}
              onClick={() => setStage(s.id)}
            >
              {s.id}
              <span className="hint">{s.hint}</span>
            </button>
          ))}
        </nav>
      </aside>
      <main className="work">
        <div className="work-head">
          <h2>{stage}</h2>
        </div>
        {stage !== "忙点拒切" && (
          flash.text ? (
            <p className={`flash${flash.bad ? " bad" : ""}`}>{flash.text}</p>
          ) : (
            <p className="flash" />
          )
        )}
        {panel}
      </main>
    </div>
  );
}
