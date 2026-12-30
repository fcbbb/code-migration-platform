/**
 * Component Method library — DSH browser half.
 *
 * The single 组件中心 sidebar entry opens the
 * main panel to a Chinese component-library browser.  This is not the old
 * session-scoped "Pipeline" right-sidebar tab.
 */

window.__ModuleLoader__.load({
  id: "@component-method/dsh-console",
  factory: (require) => {
    var module = { exports: {} };
    var exports = module.exports;

    const React = require("react");
    const h = React.createElement;

    const PANEL_ID = "component-library";
    const NS = "component-method-library";
    const API = "/component-method/api";

    function ensureStyles() {
      if (typeof document === "undefined") return;
      if (document.getElementById("cm-library-style")) return;
      const style = document.createElement("style");
      style.id = "cm-library-style";
      style.textContent = `
        .cm-library {
          --cm-gap: 14px;
          box-sizing: border-box;
          display: flex;
          flex-direction: column;
          gap: var(--cm-gap);
          height: 100%;
          min-height: 0;
          overflow: auto;
          padding: 18px 22px 28px;
          color: var(--dsw-alias-label-primary, #1f2328);
          background: var(--dsw-alias-bg-base, transparent);
          font: 13px/1.5 var(--dsw-font-sans, system-ui, -apple-system, "Segoe UI", sans-serif);
        }
        .cm-library__header {
          display: flex;
          align-items: flex-start;
          justify-content: space-between;
          gap: 16px;
          flex-wrap: wrap;
        }
        .cm-library__title {
          margin: 0;
          font-size: 20px;
          line-height: 28px;
          font-weight: 650;
          letter-spacing: .01em;
        }
        .cm-library__subtitle {
          margin: 3px 0 0;
          color: var(--dsw-alias-label-tertiary, #6b7280);
          font-size: 12px;
        }
        .cm-library__actions { display: flex; gap: 8px; align-items: center; }
        .cm-library__button {
          font: inherit;
          color: inherit;
          background: var(--dsw-alias-bg-l2, rgba(127,127,127,.10));
          border: .5px solid var(--dsw-alias-border-l1, rgba(127,127,127,.35));
          border-radius: 7px;
          padding: 6px 11px;
          cursor: pointer;
        }
        .cm-library__button:hover { background: var(--dsw-alias-bg-l3, rgba(127,127,127,.18)); }
        .cm-library__button[data-primary="true"] {
          color: var(--dsw-alias-state-business-primary, #1d4ed8);
          border-color: color-mix(in srgb, var(--dsw-alias-state-business-primary, #1d4ed8) 45%, transparent);
        }
        .cm-library__stats {
          display: grid;
          grid-template-columns: repeat(3, minmax(120px, 1fr));
          gap: 10px;
        }
        .cm-library__stat {
          border: .5px solid var(--dsw-alias-border-l1, rgba(127,127,127,.35));
          border-radius: 9px;
          padding: 10px 12px;
          background: var(--dsw-alias-bg-l2, rgba(127,127,127,.05));
        }
        .cm-library__stat-value { font-size: 22px; line-height: 26px; font-weight: 650; }
        .cm-library__stat-label {
          margin-top: 2px;
          color: var(--dsw-alias-label-tertiary, #6b7280);
          font-size: 11px;
        }
        .cm-library__toolbar {
          display: flex;
          gap: 8px;
          align-items: center;
          flex-wrap: wrap;
        }
        .cm-library__search,
        .cm-library__select {
          font: inherit;
          color: inherit;
          background: var(--dsw-alias-bg-l2, rgba(127,127,127,.08));
          border: .5px solid var(--dsw-alias-border-l1, rgba(127,127,127,.35));
          border-radius: 7px;
          padding: 7px 10px;
          min-height: 32px;
        }
        .cm-library__search { flex: 1 1 320px; min-width: 200px; }
        .cm-library__select { flex: 0 0 auto; max-width: 240px; }
        .cm-library__body {
          display: grid;
          grid-template-columns: minmax(0, 1fr);
          gap: 16px;
          min-height: 0;
        }
        .cm-library__body[data-detail="true"] {
          grid-template-columns: minmax(0, 1fr) minmax(320px, 42%);
          align-items: start;
        }
        .cm-library__list { min-width: 0; display: flex; flex-direction: column; gap: 18px; }
        .cm-library__group { min-width: 0; }
        .cm-library__group-head {
          display: flex;
          align-items: baseline;
          gap: 8px;
          margin: 0 0 8px;
          flex-wrap: wrap;
        }
        .cm-library__group-title {
          font-weight: 600;
          font-size: 13px;
          overflow-wrap: anywhere;
        }
        .cm-library__group-meta {
          color: var(--dsw-alias-label-tertiary, #6b7280);
          font-size: 11px;
        }
        .cm-library__grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(270px, 1fr));
          gap: 9px;
        }
        .cm-library__card {
          display: flex;
          flex-direction: column;
          gap: 6px;
          min-width: 0;
          text-align: left;
          font: inherit;
          color: inherit;
          background: var(--dsw-alias-bg-l2, rgba(127,127,127,.05));
          border: .5px solid var(--dsw-alias-border-l1, rgba(127,127,127,.32));
          border-radius: 9px;
          padding: 10px 11px;
          cursor: pointer;
        }
        .cm-library__card:hover { background: var(--dsw-alias-bg-l3, rgba(127,127,127,.13)); }
        .cm-library__card[data-active="true"] {
          border-color: var(--dsw-alias-state-business-primary, #1d4ed8);
          box-shadow: 0 0 0 1px color-mix(in srgb, var(--dsw-alias-state-business-primary, #1d4ed8) 35%, transparent);
        }
        .cm-library__card-title {
          font-weight: 600;
          font-size: 13px;
          line-height: 1.4;
          overflow-wrap: anywhere;
        }
        .cm-library__card-excerpt {
          margin: 0;
          color: var(--dsw-alias-label-secondary, #4b5563);
          font-size: 12px;
          display: -webkit-box;
          -webkit-line-clamp: 3;
          -webkit-box-orient: vertical;
          overflow: hidden;
        }
        .cm-library__badges { display: flex; gap: 4px; flex-wrap: wrap; }
        .cm-library__badge {
          border-radius: 999px;
          padding: 1px 7px;
          font-size: 10px;
          line-height: 16px;
          background: var(--dsw-alias-bg-l3, rgba(127,127,127,.16));
          color: var(--dsw-alias-label-secondary, #4b5563);
          max-width: 100%;
          overflow: hidden;
          text-overflow: ellipsis;
          white-space: nowrap;
        }
        .cm-library__badge[data-tone="selected"] {
          color: var(--dsw-alias-state-success-primary, #15803d);
          background: color-mix(in srgb, var(--dsw-alias-state-success-primary, #15803d) 12%, transparent);
        }
        .cm-library__badge[data-tone="kind"] {
          color: var(--dsw-alias-state-business-primary, #1d4ed8);
          background: color-mix(in srgb, var(--dsw-alias-state-business-primary, #1d4ed8) 11%, transparent);
        }
        .cm-library__badge[data-tone="unpublished"] {
          color: var(--dsw-alias-state-warning-primary, #b45309);
          background: color-mix(in srgb, var(--dsw-alias-state-warning-primary, #b45309) 13%, transparent);
        }
        .cm-library__meta {
          color: var(--dsw-alias-label-tertiary, #6b7280);
          font-size: 10px;
          overflow-wrap: anywhere;
        }
        .cm-library__detail {
          position: sticky;
          top: 0;
          border: .5px solid var(--dsw-alias-border-l1, rgba(127,127,127,.35));
          border-radius: 10px;
          background: var(--dsw-alias-bg-l2, rgba(127,127,127,.05));
          padding: 13px;
          max-height: calc(100vh - 150px);
          overflow: auto;
        }
        .cm-library__detail-head {
          display: flex;
          align-items: flex-start;
          justify-content: space-between;
          gap: 8px;
        }
        .cm-library__detail-title {
          margin: 0;
          font-size: 15px;
          line-height: 1.4;
          font-weight: 650;
          overflow-wrap: anywhere;
        }
        .cm-library__close {
          flex: none;
          border: none;
          background: transparent;
          color: var(--dsw-alias-label-tertiary, #6b7280);
          cursor: pointer;
          font-size: 18px;
          line-height: 18px;
          padding: 0 2px;
        }
        .cm-library__section { margin-top: 12px; }
        .cm-library__section-title {
          margin: 0 0 5px;
          font-size: 11px;
          font-weight: 650;
          letter-spacing: .04em;
          color: var(--dsw-alias-label-tertiary, #6b7280);
        }
        .cm-library__section p,
        .cm-library__section ul {
          margin: 0;
          color: var(--dsw-alias-label-secondary, #4b5563);
          font-size: 12px;
          overflow-wrap: anywhere;
        }
        .cm-library__section ul { padding-left: 18px; }
        .cm-library__section li { margin: 3px 0; }
        .cm-library__pre {
          margin: 0;
          white-space: pre-wrap;
          overflow-wrap: anywhere;
          font: 11px/1.45 var(--dsw-font-mono, ui-monospace, SFMono-Regular, Menlo, monospace);
          color: var(--dsw-alias-label-secondary, #4b5563);
          max-height: 320px;
          overflow: auto;
        }
        .cm-library__empty {
          border: 1px dashed var(--dsw-alias-border-l1, rgba(127,127,127,.45));
          border-radius: 10px;
          padding: 24px;
          text-align: center;
          color: var(--dsw-alias-label-secondary, #4b5563);
        }
        .cm-library__empty h3 { margin: 0 0 8px; font-size: 15px; color: inherit; }
        .cm-library__empty p { margin: 6px 0; }
        .cm-library__empty pre {
          text-align: left;
          display: inline-block;
          max-width: 100%;
          margin: 10px auto;
          padding: 9px 11px;
          border-radius: 7px;
          background: var(--dsw-alias-bg-l2, rgba(127,127,127,.08));
          white-space: pre-wrap;
          overflow-wrap: anywhere;
          font: 11px/1.45 var(--dsw-font-mono, ui-monospace, monospace);
        }
        .cm-library__error {
          color: var(--dsw-alias-state-error-primary, #b91c1c);
          white-space: pre-wrap;
          font-size: 12px;
        }
        .cm-library__loading { color: var(--dsw-alias-label-tertiary, #6b7280); padding: 8px 0; }
        .cm-tool {
          border: .5px solid var(--dsw-alias-border-l1, rgba(127,127,127,.35));
          border-radius: 8px;
          padding: 8px;
          background: var(--dsw-alias-bg-l2, rgba(127,127,127,.06));
        }
        .cm-tool__title { font-weight: 600; margin-bottom: 4px; }
        .cm-tool__pre {
          margin: 0;
          white-space: pre-wrap;
          overflow-wrap: anywhere;
          font: 11px/1.4 var(--dsw-font-mono, ui-monospace, monospace);
          max-height: 260px;
          overflow: auto;
        }
        .cm-tool__error { color: var(--dsw-alias-state-error-primary, #b91c1c); white-space: pre-wrap; }
        .cm-library { --cm-accent: var(--dsw-alias-state-business-primary, #2563eb); --cm-edge: var(--dsw-alias-border-l1, #80808045); --cm-surface: var(--dsw-alias-bg-l2, #8881); --cm-sub: var(--dsw-alias-label-secondary, #56616e); font-size: 14px; container-type: inline-size; }
        .cm-library > * { flex-shrink: 0; min-width: 0; }
        .cm-library :is(button,select,input,summary):focus-visible { outline: 2px solid var(--cm-accent); outline-offset: 2px; }
        .cm-library__grid { grid-template-columns: repeat(auto-fill, minmax(min(100%, 284px), 1fr)); gap: 12px; }
        .cm-library__card { padding: 15px; gap: 9px; overflow-wrap: anywhere; align-items: flex-start; }
        .cm-library__card:hover { border-color: var(--cm-accent); }
        .cm-library__card-title { font-size: 15px; line-height: 1.55; }
        .cm-library__card-excerpt, .cm-library__section p, .cm-library__section ul { font-size: 14px; line-height: 1.75; }
        .cm-library__section-title, .cm-library__group-title { font-size: 14px; color: inherit; }
        .cm-library__meta, .cm-library__group-meta, .cm-library__stat-label, .cm-note, .cm-library__subtitle { font-size: 12px; color: var(--cm-sub); overflow-wrap: anywhere; }
        .cm-library__meta { margin-top: auto; }
        .cm-library__badge { font-size: 12px; padding: 3px 8px; }
        .cm-library__badge[data-tone='error'] { color: var(--dsw-alias-state-error-primary, #b91c1c); background: #ef444418; }
        .cm-library__detail { padding: 18px; min-width: 0; max-height: calc(100dvh - 115px); box-sizing: border-box; }
        .cm-library__detail .cm-tabs { margin: 15px 0; }
        .cm-library__detail .cm-library__button, .cm-library__detail .cm-note { margin-top: 12px; }
        .cm-library__detail-title { font-size: 18px; }
        .cm-library__select, .cm-library__search { min-width: 0; max-width: 100%; }
        .cm-library__pre { font-size: 13px; background: var(--cm-surface); padding: 12px; border-radius: 6px; line-height: 1.65; }
        .cm-tabs, .cm-line { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; min-width: 0; }
        .cm-tabs { border-bottom: 1px solid var(--cm-edge); gap: 0 16px; }
        .cm-tabs button { cursor: pointer; color: var(--cm-sub); font: inherit; background: none; padding: 8px 0; border: 0; border-bottom: 2px solid transparent; }
        .cm-tabs button[aria-pressed=true] { color: var(--cm-accent); border-color: currentColor; font-weight: 650; }
        .cm-tabs button:hover { color: var(--cm-accent); }
        .cm-box { display: grid; grid-template-columns: minmax(0, 1fr); justify-items: start; gap: 12px; border: 1px solid var(--cm-edge); border-radius: 12px; padding: 16px; overflow-wrap: anywhere; }
        .cm-box > *, .cm-line > * { min-width: 0; max-width: 100%; }
        .cm-box .cm-line > strong { font-size: 16px; }
        .cm-box .cm-line .cm-library__select { max-width: min(450px, 100%); }
        .cm-editor { display: grid; gap: 8px; }
        .cm-editor textarea { resize: vertical; }
        .cm-entry, .cm-fold { border-top: 1px solid var(--cm-edge); margin-top: 12px; padding-top: 10px; overflow-wrap: anywhere; }
        .cm-entry > .cm-library__badge { display: inline-block; margin-left: 6px; vertical-align: middle; }
        .cm-fold { width: 100%; }
        .cm-fold summary { cursor: pointer; color: var(--cm-sub); }
        .cm-fold[open] summary { margin-bottom: 10px; }
        .cm-runs { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 235px), 1fr)); max-height: 265px; gap: 8px; overflow: auto; padding: 3px; }
        .cm-stages { width: 100%; display: grid; grid-template-columns: repeat(auto-fit, minmax(min(115px, 100%), 1fr)); gap: 6px; }
        .cm-stages > div { background: var(--cm-surface); padding: 12px 10px; border-radius: 7px; display: flex; gap: 6px; flex-direction: column; align-items: start; }
        .cm-diff { width: 100%; max-height: 54dvh; overflow: auto; border: 1px solid var(--cm-edge); border-radius: 8px; box-sizing: border-box; }
        .cm-diff table { width: 100%; min-width: 600px; table-layout: fixed; border-spacing: 0; text-align: left; }
        .cm-diff th { position: sticky; top: 0; background: var(--dsw-alias-bg-base, #f4f5f7); padding: 8px 12px; }
        .cm-diff td { vertical-align: top; font: 13px/1.6 var(--dsw-font-mono, monospace); padding: 2px 8px; }
        .cm-diff td + td, .cm-diff th + th { border-left: 1px solid var(--cm-edge); }
        .cm-diff td span { color: var(--cm-sub); float: left; width: 6ch; white-space: pre; text-align: right; }
        .cm-diff code { display: block; white-space: pre-wrap; margin-left: 7ch; overflow-wrap: anywhere; tab-size: 4; font: inherit; }
        .cm-diff [data-side=left] { background: color-mix(in srgb, var(--dsw-alias-state-error-primary, #ef4444) 13%, transparent); }
        .cm-diff [data-side=right] { background: color-mix(in srgb, var(--dsw-alias-state-success-primary, #16a34a) 14%, transparent); }
        .cm-diff .cm-gap { text-align: center; color: var(--cm-sub); background: var(--cm-surface); }
        @container (max-width: 780px) {
          .cm-library__body[data-detail=true] { grid-template-columns: minmax(0, 1fr); }
          .cm-library__detail { grid-row: 1; position: static; max-height: none; }
          .cm-library__stats { grid-template-columns: repeat(3, minmax(0, 1fr)); }
          .cm-library__search { flex-basis: 100%; }
          .cm-tabs { gap: 0 11px; }
        }
        @media (max-width: 980px) {
          .cm-library { padding: 14px 16px 22px; }
        }
      `;
      document.head.appendChild(style);
    }

    async function api(path, options) {
      const response = await fetch(`${API}${path}`, {
        credentials: "same-origin",
        ...options,
        headers: {
          ...(options && options.body ? { "content-type": "application/json" } : {}),
          ...((options && options.headers) || {}),
        },
      });
      if (!response.ok) {
        let detail = `${response.status} ${response.statusText}`;
        try {
          const payload = await response.json();
          if (payload && payload.error) detail = payload.error;
        } catch {
          /* ignore */
        }
        throw new Error(detail);
      }
      return response.json();
    }

    function statusClass(status) {
      return String(status || "unknown").toLowerCase();
    }

    function shortDate(value) {
      if (typeof value !== "string" || !value) return "";
      return value.replace("T", " ").replace(/(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/, "");
    }

    function LibraryIcon({ size }) {
      const edge = size || 18;
      return h(
        "svg",
        {
          width: edge,
          height: edge,
          viewBox: "0 0 24 24",
          fill: "none",
          "aria-hidden": "true",
        },
        h("path", {
          d: "M12 3.2 3.4 7.6 12 12l8.6-4.4L12 3.2Z",
          stroke: "currentColor",
          strokeWidth: 1.6,
          strokeLinejoin: "round",
        }),
        h("path", {
          d: "M3.4 12 12 16.4 20.6 12",
          stroke: "currentColor",
          strokeWidth: 1.6,
          strokeLinejoin: "round",
        }),
        h("path", {
          d: "M3.4 16.4 12 20.8l8.6-4.4",
          stroke: "currentColor",
          strokeWidth: 1.6,
          strokeLinejoin: "round",
        }),
      );
    }

    function badge(text, tone) {
      if (!text) return null;
      return h(
        "span",
        { className: "cm-library__badge", "data-tone": tone || "", title: String(text) },
        String(text),
      );
    }

    function DetailSection({ title, value }) {
      if (value === null || value === undefined || value === "") return null;
      let body;
      if (Array.isArray(value)) {
        body = h(
          "ul",
          null,
          ...value.map((item, index) =>
            h(
              "li",
              { key: index },
              typeof item === "string" ? item : JSON.stringify(item, null, 2),
            ),
          ),
        );
      } else if (typeof value === "object") {
        body = h("pre", { className: "cm-library__pre" }, JSON.stringify(value, null, 2));
      } else {
        body = h("p", null, String(value));
      }
      return h(
        "div",
        { className: "cm-library__section" },
        h("h4", { className: "cm-library__section-title" }, title),
        body,
      );
    }

    const terms = new Map(Object.entries({
      'platform-abstraction': '平台抽象', 'file-system/io': '文件读写', 'file-system/metadata': '文件元数据',
      process: '进程管理', ipc: '进程间通信', threading: '线程管理', synchronization: '同步机制',
      'dynamic-loading': '动态加载', 'error-handling': '异常处理', time: '时间处理', memory: '内存管理',
      build: '构建', networking: '网络通信', 'gpu-compute': 'GPU 计算', 'memory-transfer': '内存传输',
      'launch-config': '启动配置', 'signal-processing': '信号处理', 'vector-math': '向量计算',
      'numerical-tolerance': '数值容差', other: '其他', io: '输入输出', validation: '数据校验',
      parsing: '解析', serialization: '序列化', pagination: '分页', retry: '重试', caching: '缓存',
      python: 'Python', java: 'Java', cpp: 'C++', validated: '验证通过', unverified: '未验证',
      confirmed: '审核确认', confirmed_with_warnings: '审核确认（有提醒）', publish: '审核通过',
      replay: '离线复演', local_passed: '本地测试通过', local_failed: '本地测试失败',
      scanning: '扫描中', extracting: '抽取与验证中', clone: '代码克隆', skeleton: '语法结构', ast: '语法结构',
      scanned: '扫描完成', no_candidates: '无候选', no_components: '无可发布组件', validation_failed: '验证失败',
      preparing: '准备中', running: '运行中', published: '已发布', completed: '已完成', queued: '排队中',
      pending: '待处理', failed: '失败', passed: '验证通过', experimental_complete: '实验完成 · 未交付',
      direct: '直接迁移', batch: '分批迁移', codemeepo: 'CodeMeepo', cold_start: '冷启动',
      component_assisted: '组件辅助', case_assisted: '案例辅助', host: '宿主环境', docker: 'Docker',
      added: '新增', deleted: '删除', modified: '修改', reference_pattern: '参考模式', stable_entrypoint: '稳定入口',
      'source-migration': '迁移案例', test: '测试', review: '审核', replay: '复现',
    }));
    const label = value => terms.get(value) || String(value || '');
    const array = v => Array.isArray(v) ? v : [];
    const isMigration = row => row.kind === 'transformation' || /^(shared:)?migration:/.test(row.taskId);
    const date = time => new Date(time).toLocaleString('zh-CN', { hour12: false });
    const groupName = id => id.replace(/^shared:/, '共享 · ').replace(/^(共享 · )?migration:/, '$1迁移组件 · ').replace(/^(共享 · )?general:/, '$1共性组件 · ');
    function button(name, click, active = false) {
      return h('button', { type: 'button', className: 'cm-library__button', onClick: click, 'data-primary': active }, name);
    }
    function tabs(items, selected, select) {
      return h('div', { className: 'cm-tabs' }, ...items.map(([key, title]) =>
        h('button', { type: 'button', key, 'aria-pressed': key === selected, onClick: () => select(key) }, title)));
    }
    function stateBadge(value) {
      if (!value) return null;
      const ok = ['local_passed', 'passed', 'validated', 'published', 'completed', 'publish', 'scanned', 'confirmed'].includes(value);
      const failed = ['local_failed', 'failed', 'validation_failed'].includes(value);
      return badge((ok ? '✓ ' : failed ? '× ' : '○ ') + label(value), ok ? 'selected' : failed ? 'error' : 'kind');
    }
    function note(...children) { return h('div', { className: 'cm-note' }, ...children); }
    function empty(message) { return h('div', { className: 'cm-library__empty' }, message); }
    function fold(title, content, key) {
      return content ? h('details', { className: 'cm-fold', key }, h('summary', null, title), content) : null;
    }
    function code(value) { return value ? h('pre', { className: 'cm-library__pre' }, value) : null; }
    function section(title, value) {
      if (!value || (Array.isArray(value) && !value.length)) return null;
      return h(DetailSection, { title, value });
    }
    function copyControl(value, title) {
      return h(CopyButton, { value, title });
    }
    function CopyButton({ value, title }) {
      const [message, setMessage] = React.useState('');
      React.useEffect(() => {
        if (!message) return;
        const timer = setTimeout(() => setMessage(''), 2200);
        return () => clearTimeout(timer);
      }, [message]);
      return button(message || title, async () => {
        try { await navigator.clipboard.writeText(value); setMessage('✓ 已复制'); }
        catch { setMessage('请手动选择复制'); }
      });
    }

    // Keep original prose intact. Older English cards get a factual Chinese synopsis, not a guessed translation.
    function synopsis(row) {
      const parts = [];
      if (row.review?.verdict === 'publish') parts.push('审核通过');
      if (row.rules) parts.push(`${row.rules} 条映射规则`);
      if (row.provenance?.task_ids?.length) parts.push(`来自 ${row.provenance.task_ids.length} 个案例`);
      if (row.sources?.length) parts.push(`${row.sources.length} 个来源文件`);
      if (row.entrypoints?.length) parts.push(`入口验证通过 ${row.verified}/${row.entrypoints.length}`);
      return parts.join(' · ');
    }
    const loadingText = new Map([
      ['Add the component root to the existing Python import path and import the declared modules and symbols.', '将组件根目录加入 Python 的模块搜索路径，再导入声明的模块和符号。'],
      ["Add this component's include directory to the existing C++ build and compile its source files with the repository toolchain.", '将组件的 include 目录加入 C++ 构建配置，使用项目原有工具链编译组件源码。'],
      ['Compile the component sources with the repository JDK; add the resulting classes to its existing classpath.', '使用项目的 JDK 编译组件源码，再将生成的类加入现有 classpath。'],
    ]);
    function displayKey(row) { return `cm:display:${row.displayKey}`; }
    function localDisplay(row) {
      if (!row.displayKey) return null;
      try {
        const value = JSON.parse(localStorage.getItem(displayKey(row)));
        if (typeof value?.title === 'string' && typeof value?.summary === 'string') return value;
      } catch { /* Private browsing or cleared storage: keep the published text. */ }
      return null;
    }
    function DisplayEditor({ row, save }) {
      const [title, setTitle] = React.useState(row.display?.title || '');
      const [summary, setSummary] = React.useState(row.display?.summary || '');
      const [error, setError] = React.useState('');
      function apply(display) {
        try {
          if (display) localStorage.setItem(displayKey(row), JSON.stringify(display));
          else localStorage.removeItem(displayKey(row));
          setError('');
          save(display);
        } catch { setError('浏览器无法保存，请检查本地存储权限。'); }
      }
      return fold('编辑中文展示名与简介', h('div', { className: 'cm-editor' },
        note('仅保存在此浏览器，切换组件版本后不沿用。留空的字段仍显示原文。'),
        h('input', { className: 'cm-library__search', 'aria-label': '中文展示名', placeholder: '中文展示名', maxLength: 100, value: title, onChange: e => setTitle(e.target.value) }),
        h('textarea', { className: 'cm-library__search', 'aria-label': '中文简介', rows: 3, placeholder: '用一句话解释适用场景', maxLength: 500, value: summary, onChange: e => setSummary(e.target.value) }),
        h('div', { className: 'cm-line' }, (title.trim() || summary.trim()) && button('保存展示文案', () => apply({ title: title.trim(), summary: summary.trim() }), true),
          row.display && button('恢复原文', () => { setTitle(''); setSummary(''); apply(null); })),
        error && note(error)));
    }
    function ComponentContent({ detail, row, save }) {
      const [tab, setTab] = React.useState('overview');
      const m = detail.metadata || {}, contract = m.protocol_contract || {};
      const migration = isMigration(row), entries = array(m.entrypoints);
      const provenance = m.provenance || {};
      const intro = m.summary || m.when_to_use || row.summary || row.whenToUse;
      const original = intro && !/[\u3400-\u9fff]/.test(intro);
      return h(React.Fragment, null,
        note(groupName(row.taskId), synopsis(row) && ` · ${synopsis(row)}`),
        tabs([['overview', '概述'], ['usage', migration ? '迁移规则' : '接口与源码'], ['proof', '验证与来源'], ['raw', '原始资料']], tab, setTab),
        tab === 'overview' && h(React.Fragment, null,
          (row.display || row.guide) && note(`原始标题：${row.title}`),
          section('中文导读', row.guide?.summary), section('关键说明', row.guide?.points),
          section('本地简介', row.display?.summary),
          row.displayKey && h(DisplayEditor, { row, save }),
          section(original ? '原文说明' : migration ? '适用场景' : '功能说明', intro),
          section('适用条件', contract.extension_trigger || (m.summary && m.when_to_use)),
          section('覆盖情况', contract.covered_variants || m.covers), section('行为保证', contract.downstream_guarantee),
          section('适用平台', array(m.applicability?.os).join('、')), section('环境要求', m.applicability?.constraints),
          section('能力边界', m.boundary || contract.boundary), section('限制', m.limitations),
          section('注意事项', m.pitfalls),
          button(migration ? '查看迁移规则 →' : '查看接口与源码 →', () => setTab('usage'), true)),
        tab === 'usage' && (migration ? h(React.Fragment, null,
          section('中文导读', row.guide?.points), section('映射规则', m.mapping_rules), section('语义变化', m.semantic_deltas),
          section('操作步骤', m.procedure), section('注意事项', m.pitfalls), section('验证方法', m.verification),
          !m.mapping_rules && !m.procedure && !row.guide && note('当前记录缺少结构化规则，请查看原始资料。')) : h(React.Fragment, null,
          section('加载方式', loadingText.get(m.loading_instructions) || m.loading_instructions),
          section(label(contract.reuse_interface?.mode) || '复用接口', contract.reuse_interface?.value),
          ...entries.map((e, i) => h('div', { key: i, className: 'cm-entry' },
            h('strong', null, e.qualified_name || e.name || e.entrypoint_id), stateBadge(e.validation_status), code(e.signature))),
          ...array(detail.sources).map(file => fold(file.name, h(React.Fragment, null, copyControl(file.content, '复制源码'), code(file.content)), file.name)),
          !detail.sources?.length && note('当前制品没有可预览的源码，请查阅原始资料。'))),
        tab === 'proof' && h(React.Fragment, null,
          section('验证方法', m.verification), section('协议审核', label(m.protocol_status || m.review?.verdict || m.review?.status)),
          ...entries.map((e, i) => h('div', { key: i, className: 'cm-entry' }, e.qualified_name || e.name, stateBadge(e.validation_status))),
          section('来源项目', provenance.projects), section('来源任务', provenance.task_ids || m.source_migrations),
          ...array(m.evidence).map((e, i) => h('div', { key: i, className: 'cm-entry' },
            typeof e === 'string' ? e : h(React.Fragment, null,
              h('strong', null, e.file_id ? `${e.file_id}${e.line_start ? `:${e.line_start}–${e.line_end || e.line_start}` : ''}` : [e.project, e.task_id, label(e.role)].filter(Boolean).join(' · ')),
              e.claim && h('div', null, e.claim), e.commit && note(`提交：${e.commit}`)))),
          !migration && !entries.length && !m.verification && note('该记录未提供入口级验证结果。')),
        tab === 'raw' && h(React.Fragment, null,
          note(`组件 ID：${row.bundleId}`), copyControl(row.bundleId, '复制组件 ID'),
          fold('README', code(detail.readme?.content)), fold('组件元数据 JSON', code(JSON.stringify(m, null, 2))),
          fold('发布清单', code(JSON.stringify(detail.record, null, 2)))));
    }

    // Ignore late replies after a workspace, run or file switch. Poll only while this view is visible.
    function useRecord(url, revision, poll) {
      const [state, setState] = React.useState({});
      React.useEffect(() => {
        if (!url) return;
        let stopped = false, timer;
        async function read() {
          try {
            const value = await api(url);
            if (!stopped) setState({ url, value });
          } catch (error) {
            if (!stopped) setState({ url, error: error.message });
          }
          if (poll && !stopped) timer = setTimeout(read, 5000);
        }
        read();
        return () => { stopped = true; clearTimeout(timer); };
      }, [url, revision, poll]);
      return state.url === url ? state : {};
    }
    function pending(error) {
      return error ? h('div', { className: 'cm-library__error' }, error) : note('正在读取记录…');
    }
    function diffRows(chunks) {
      let left = 0, right = 0;
      const rows = [];
      function lines(chunk) {
        const text = chunk.value.replace(/\r\n/g, '\n');
        const values = text.split('\n');
        if (text.endsWith('\n')) values.pop();
        else values[values.length - 1] += '  ↵ 无末尾换行';
        return values;
      }
      for (let i = 0; i < chunks.length; i++) {
        const part = chunks[i];
        if (!part.added && !part.removed) {
          const values = lines(part);
          values.forEach((line, j) => {
            left++; right++;
            if (values.length > 10 && j >= 3 && j < values.length - 3) {
              if (j === 3) rows.push({ gap: values.length - 6 });
            } else rows.push({ left, right, before: line, after: line });
          });
          continue;
        }
        const removed = part.removed ? lines(part) : [];
        const added = part.added ? lines(part) : chunks[i + 1]?.added ? lines(chunks[++i]) : [];
        for (let j = 0; j < Math.max(removed.length, added.length); j++) {
          rows.push({ changed: true, left: j < removed.length ? ++left : null, right: j < added.length ? ++right : null,
            before: removed[j], after: added[j] });
        }
      }
      return rows;
    }
    function DiffView({ scope, run, revision }) {
      const [index, setIndex] = React.useState(Math.max(0, run.files.findIndex(f => f.name === run.focus)));
      const { value, error } = useRecord(`/activity/${run.id}/diff/${index}${scope}`, revision, false);
      const chunks = array(value?.chunks);
      const rows = React.useMemo(() => diffRows(chunks), [value]);
      const count = key => chunks.reduce((sum, c) => sum + (c[key] ? c.count : 0), 0);
      return h('section', { className: 'cm-box' },
        h('div', { className: 'cm-line' }, h('strong', null, `代码对比 · ${run.files.length} 个变更文件`),
          h('select', { 'aria-label': '变更文件', className: 'cm-library__select', value: index, onChange: e => setIndex(Number(e.target.value)) },
            ...run.files.map((f, i) => h('option', { key: i, value: i }, `${label(f.change)} · ${f.name}`))),
          chunks.length > 0 && note(`本文件 +${count('added')} / −${count('removed')} 行`)),
        !value ? pending(error) : value.message ? note(value.message) : !rows.length ? note('文件内容为空或仅编码不同。') :
          h('div', { className: 'cm-diff', tabIndex: 0, 'aria-label': '迁移前后逐行对比' },
            h('table', null, h('thead', null, h('tr', null, h('th', null, '迁移前'), h('th', null, '迁移后'))),
              h('tbody', null, ...rows.map((r, i) => h('tr', { key: i }, r.gap ? h('td', { colSpan: 2, className: 'cm-gap' }, `··· ${r.gap} 行未变 ···`) :
                ['left', 'right'].map((side, j) => h('td', { key: side, 'data-side': r.changed && r[side] ? side : '' },
                  r[side] && h('span', null, `${r[side]} ${r.changed ? (j ? '+' : '−') : ' '}`), r[side] && h('code', null, j ? r.after : r.before)))))))));
    }
    function ProcessLog({ scope, job }) {
      const live = ['running', 'preparing', 'scanning', 'extracting'].includes(job.status);
      const [open, setOpen] = React.useState(live);
      const scenario = job.kind === 'migration' ? `/${encodeURIComponent(job.scenario)}` : '';
      const { value, error } = useRecord(open && `/activity/process/${encodeURIComponent(job.id)}${scenario}${scope}`, job.updated, open);
      return h('details', { className: 'cm-fold', open, onToggle: e => setOpen(e.currentTarget.open) },
        h('summary', null, h('strong', null, '后台过程'), open ? ' · 最新记录在上，每 5 秒刷新' : ' · 展开查看'),
        open && (!value ? pending(error) : h(React.Fragment, null,
          !value.entries.length && note('等待第一条阶段记录。'),
          h('div', { style: { maxHeight: '320px', overflow: 'auto' } }, ...value.entries.map((item, index) =>
            h('div', { key: index, className: 'cm-entry' },
              h('div', { className: 'cm-line' }, note(new Date(item.time).toLocaleTimeString('zh-CN')), h('strong', null, item.label)),
              item.detail && h('div', null, item.detail)))),
          value.limited && note('仅展示部分阶段记录。'),
          note('时间为阶段文件的最近更新时间。工具返回不代表测试通过。'))));
    }
    function RunPanel({ scope, row, revision, viewVersions, openLibrary }) {
      const { value: r, error } = useRecord(`/activity/${row.id}${scope}`, `${revision}:${row.updated}`, row.status === 'running' || row.status === 'preparing');
      if (!r) return pending(error);
      if (r.mode === 'replay') return h(React.Fragment, null,
        h('section', { className: 'cm-box' },
          h('div', { className: 'cm-line' }, h('strong', null, r.title), badge('离线复演', 'kind'), stateBadge(r.status)),
          note(r.origin), h('div', null, h('strong', null, '验证边界 · '), r.scope),
          note(r.platform, ' · 非现场生成，未写入正式案例库'),
          section('关键改动与验收依据', r.points),
          h('div', { className: 'cm-line' }, button('查看场景组件 →', () => openLibrary(`migration:${r.scenario}`)),
            copyControl(`python3 -I replay.py ${r.task}`, '复制工作区复演命令')),
          fold(`本地测试输出 · 退出码 ${r.returncode}`, code([r.command, r.output, r.report].join('\n')))),
        r.files.length > 0 ? h(DiffView, { scope, run: r, revision }) : note('没有可对比的快照。'));
      const failed = r.status === 'failed', checked = r.checkStatus || r.checkId;
      const stages = [
        ['项目准备', r.prepared ? 'completed' : r.status === 'preparing' ? 'running' : failed ? 'failed' : null],
        ['代码迁移', r.published ? 'completed' : r.status === 'running' ? 'running' : failed && r.prepared ? 'failed' : null],
        ['独立验证', r.checkStatus || (checked ? r.status : r.published ? 'unverified' : null)],
        ['案例收录', r.archived ? 'completed' : null],
      ];
      if (r.mode !== 'codemeepo') stages.push(['组件库更新', r.maintenance]);
      return h(React.Fragment, null,
        h('section', { className: 'cm-box' },
          h('div', { className: 'cm-line' }, h('strong', null, `${r.scenario} / ${r.task}`), stateBadge(r.status),
            badge(label(r.strategy), 'kind'), badge(label(r.mode)), badge(label(r.backend)), copyControl(r.id, '复制运行 ID')),
          h('div', { className: 'cm-stages' }, ...stages.map(([name, value]) => h('div', { key: name }, h('strong', null, name), value ? stateBadge(value) : note('无记录')))),
          r.totalBatches != null && note(`已完成 ${r.completedBatches} / ${r.totalBatches} 批`),
          (r.phase || r.milestone) && note([r.phase, r.milestone].filter(Boolean).join(' · ')),
          r.version && note(`${r.shared ? '共享' : '本地'}组件库版本：${r.version}（任务参考版本，不代表逐条采用）`),
          r.cases.length > 0 && note(`参考案例：${r.cases.join('、')}`),
          r.mode !== 'codemeepo' && h(ProcessLog, { scope, job: r }),
          r.reason && note(r.reason), r.maintenanceNote && note(`组件库更新：${r.maintenanceNote}`),
          r.nextVersion && button(`查看更新版本${r.added ? ` · 新增 ${r.added.length} 个组件` : ''} →`, viewVersions, true),
          fold('运行与交付路径', code([`运行 ID：${r.id}`, r.result && `结果：${r.result}`, r.report && `报告：${r.report}`].filter(Boolean).join('\n')))),
        r.files.length > 0 && h(DiffView, { scope, run: r, revision }),
        r.published && !r.files.length && note('没有可对比的变更快照。'),
        h('section', { className: 'cm-box' }, h('div', { className: 'cm-line' }, h('strong', null, '最近一次独立验证'), stateBadge(r.checkStatus),
          r.returncode != null && badge(`退出码 ${r.returncode}`), r.timedOut && badge('超时', 'error')),
          r.command && code(r.command), !r.checkStatus && note('未读取到验证报告，不能据此判断功能等价。'),
          r.checkStatus && note('结论仅覆盖本次验证范围。'), fold('验证输出 · 末尾最多 12,000 字符', code(r.output))));
    }
    function ScanPreview({ scope, scan }) {
      const [open, setOpen] = React.useState(false);
      const { value, error } = useRecord(open && `/activity/scans/${scan.id}${scope}`, scan.updated, false);
      return h('details', { className: 'cm-fold', onToggle: e => setOpen(e.currentTarget.open) },
        h('summary', null, `候选依据与来源文件${scan.candidates > 40 ? '（前 40 条）' : ''}`),
        open && (!value ? pending(error) : value.candidates.map((c, i) => h('div', { className: 'cm-entry', key: i },
          h('div', { className: 'cm-line' }, h('strong', null, `候选 ${i + 1}`), badge(label(c.language)),
            badge(`${c.units} 个代码单元`), badge(c.signals.map(label).join(' · '), 'kind')),
          h('div', null, c.files.join('  ·  ')), note([c.id, ...c.relations.map(label)].join(' · '))))));
    }
    function MigrationScan({ scope, scan: s, openLibrary }) {
      const stage = s.reviewed != null ? '已记录首轮审核' : s.extracted != null ? '已记录抽取结果'
        : s.extracting ? '已开始抽取规则' : s.examples != null ? '已核对案例' : '已创建任务';
      const metrics = [['输入案例', s.examples], ['抽取成功的案例', s.extracted], ['首轮审核的规则', s.reviewed], ['已发布组件', s.published]];
      return h('section', { className: 'cm-box' },
        h('div', { className: 'cm-line' }, h('strong', null, s.scenario), badge('迁移组件', 'kind'), stateBadge(s.status), note(date(s.updated))),
        h('div', { className: 'cm-stages' }, ...metrics.map(([name, count]) => h('div', { key: name }, name, h('strong', null, count ?? '—')))),
        note(s.status === 'scanned' ? '仅扫描案例，未执行抽取。' : `最近阶段：${s.published != null ? '已发布' : stage}。`,
          s.rework != null ? `首轮要求返工 ${s.rework} 条。` : '', ` 任务：${s.id}`),
        h(ProcessLog, { scope, job: s }),
        s.cases.length > 0 && fold('案例来源 · 最多 40 条', code(s.cases.join('\n'))),
        s.active && !!s.published && button('查看当前场景组件 →', () => openLibrary(`migration:${s.scenario}`)));
    }
    function ActivityPage({ scope, page, go, initialRun, initialVersion, openLibrary }) {
      const [revision, setRevision] = React.useState(0);
      const [filter, setFilter] = React.useState('');
      const [selected, setSelected] = React.useState(initialRun);
      const [version, setVersion] = React.useState(initialVersion);
      const { value, error } = useRecord(`/activity${page === 'versions' ? '/versions' : ''}${scope}`, revision, page !== 'versions');
      const rows = array(value?.[page]).filter(r => !filter || [r.scenario, r.task, r.title, r.project, r.name, r.id, label(r.status), label(r.strategy)].join(' ').toLowerCase().includes(filter.toLowerCase()));
      const current = rows.find(r => r.id === selected) || rows[0];

      return h(React.Fragment, null, h('div', { className: 'cm-library__toolbar' },
        h('input', { className: 'cm-library__search', type: 'search', placeholder: '搜索项目、场景、状态或 ID…', value: filter,
          onChange: e => { setFilter(e.target.value); setVersion(''); } }),
        note(`${rows.length} 条记录${page !== 'versions' ? ' · 每 5 秒刷新' : ''}`), button('刷新', () => setRevision(n => n + 1))),
        !value ? pending(error) : !rows.length ? empty(filter ? '没有匹配的记录。' : ({ runs: '暂无迁移记录。在当前会话发起项目迁移后，可在这里查看进度和结果。', scans: '暂无扫描记录。在当前会话发送“扫描当前仓库，只扫描不抽取”。', versions: '暂无本地版本。组件库发布后会出现在这里。' })[page]) : null,
        page === 'runs' && current && h(React.Fragment, null,
          h('div', { className: 'cm-runs' }, ...rows.map(r => h('button', { type: 'button', key: r.id, className: 'cm-library__card', 'data-active': r.id === current.id, onClick: () => setSelected(r.id) },
            h('strong', null, r.title || `${r.scenario} / ${r.task}`), h('div', { className: 'cm-line' }, stateBadge(r.status), label(r.strategy || r.mode)), note(`${date(r.updated)} · ${r.id.slice(0, 8)}`)))),
          h(RunPanel, { key: current.id, scope, row: current, revision, openLibrary, viewVersions: () => go('versions', current.nextVersion) })),
        page === 'scans' && rows.map(s => s.kind === 'migration' ? h(MigrationScan, { key: s.id, scope, scan: s, openLibrary }) : h('section', { key: s.id, className: 'cm-box' },
          h('div', { className: 'cm-line' }, h('strong', null, s.project), badge('共性组件', 'kind'), stateBadge(s.status), badge(s.languages.map(label).join(' / ')), note(date(s.updated))),
          h('div', { className: 'cm-stages' }, ...[['源码文件', s.files], ['候选组件', s.candidates], ['上下文包', s.packets], ['已发布', s.published]].map(([name, count]) => h('div', { key: name }, name, h('strong', null, count ?? '—')))),
          note(`任务：${s.id}`, s.reused ? ` · 复用扫描：${s.reused}` : '', s.failures ? ` · ${s.failures} 个组件验证失败` : ''),
          h(ProcessLog, { scope, job: s }),
          !!s.candidates && h(ScanPreview, { scope, scan: s }),
          !!s.published && button('查看当前项目组件 →', () => openLibrary(`general:${s.project}`)))),
        page === 'versions' && version && button('显示全部版本', () => setVersion('')),
        page === 'versions' && version && value && !rows.some(r => r.id === version) && empty('该版本的清单不可用。'),
        page === 'versions' && rows.filter(r => !version || r.id === version).map(v => h('section', { key: `${v.kind}/${v.name}/${v.id}`, className: 'cm-box' },
          h('div', { className: 'cm-line' }, h('strong', null, groupName(`${v.kind}:${v.name}`)), badge(v.current ? '● 当前使用' : '版本快照', v.current ? 'selected' : ''),
            badge(`${v.count} 个组件`), v.added && badge(`新增 ${v.added.length} 个`, 'kind'), note(date(v.updated))),
          note(`版本：${v.id}`), v.added?.length ? section('本次新增', v.added.map(a => a.title)) : null,
          h('div', { className: 'cm-line' }, v.run && button(`来源任务：${v.task} →`, () => go('runs', v.run)),
            v.current && button('浏览当前组件 →', () => openLibrary(`${v.kind}:${v.name}`), true)))));
    }

    function ComponentDetail({ selection, onClose, scope, save }) {
      const [detail, setDetail] = React.useState(null);
      const [error, setError] = React.useState("");
      React.useEffect(() => {
        if (!selection) return undefined;
        let cancelled = false;
        setDetail(null);
        setError("");
        api(
          `/components/${encodeURIComponent(selection.taskId)}/${encodeURIComponent(selection.bundleId)}${scope}`,
        )
          .then((payload) => {
            if (!cancelled) setDetail(payload);
          })
          .catch((exc) => {
            if (!cancelled) setError(String(exc.message || exc));
          });
        return () => {
          cancelled = true;
        };
      }, [selection?.taskId, selection?.bundleId, scope]);

      const panel = React.useRef(null);
      React.useEffect(() => { if (selection) panel.current?.scrollIntoView({ block: 'nearest' }); }, [selection]);
      if (!selection) return null;
      return h(
        "aside",
        { className: "cm-library__detail", ref: panel },
        h(
          "div",
          { className: "cm-library__detail-head" },
          h(
            "h3",
            { className: "cm-library__detail-title" },
            selection.display?.title || selection.guide?.title || detail?.title || selection.title || selection.bundleId,
          ),
          h(
            "button",
            { type: "button", className: "cm-library__close", onClick: onClose, title: "关闭" },
            "×",
          ),
        ),
        h(
          "div",
          { className: "cm-library__badges", style: { marginTop: "6px" } },
          badge(isMigration(selection) ? '迁移组件' : '共性组件', 'kind'),
          badge(label(selection.capability)), badge(label(selection.language)),
          selection.missingLock ? badge('历史库 · 缺少校验锁', 'unpublished') : selection.published ? badge('✓ 已发布', 'selected') : badge('未发布', 'unpublished'),
        ),
        error ? h("div", { className: "cm-library__error" }, error) : null,
        !detail && !error ? h("div", { className: "cm-library__loading" }, "正在读取组件详情…") : null,
        detail && h(ComponentContent, { detail, row: selection, save }),
      );
    }

    function ConsolePage({ sessionId }) {
      const [location, setLocation] = React.useState({ page: 'library' });
      const { page, focus } = location;
      const go = (page, focus) => setLocation({ page, focus });
      const scope = `?sessionId=${encodeURIComponent(sessionId)}`;
      const pages = [['library', '组件库'], ['scans', '扫描与抽取'], ['runs', '迁移记录'], ['versions', '版本演化']];
      return h('div', { className: 'cm-library' },
        tabs(pages, page, key => go(key)),
        page === 'library' ? h(ComponentLibraryPage, { sessionId, focus }) :
          h(ActivityPage, { key: page, scope, page, go, initialRun: page === 'runs' ? focus : '',
            initialVersion: page === 'versions' ? focus : '', openLibrary: id => go('library', id) }));
    }

    function ComponentLibraryPage({ sessionId, focus }) {
      const scope = `?sessionId=${encodeURIComponent(sessionId)}`;
      const [data, setData] = React.useState(null);
      const [error, setError] = React.useState("");
      const [loading, setLoading] = React.useState(true);
      const [query, setQuery] = React.useState('');
      const [task, setTask] = React.useState(focus || '');
      const [kind, setKind] = React.useState('');
      const [origin, setOrigin] = React.useState("");
      const [capability, setCapability] = React.useState("");
      const [selection, setSelection] = React.useState(null);

      const refresh = React.useCallback(async () => {
        setLoading(true);
        setError("");
        try {
          const payload = await api(`/components${scope}`);
          setData({ ...payload, components: payload.components.map(row => ({ ...row, display: localDisplay(row) })) });
          setSelection(null);
        } catch (exc) {
          setError(String(exc.message || exc));
        } finally {
          setLoading(false);
        }
      }, [scope]);

      React.useEffect(() => {
        refresh();
      }, [refresh]);

      const components = data?.components || [];
      const capabilities = React.useMemo(() => {
        const values = new Set();
        for (const row of components) {
          if (row.capability) values.add(String(row.capability));
        }
        return [...values].sort((left, right) => left.localeCompare(right));
      }, [components]);

      const filtered = React.useMemo(() => {
        const needle = query.trim().toLowerCase();
        return components.filter((row) => {
          if (task && row.taskId !== task) return false;
          if (kind && isMigration(row) !== (kind === 'migration')) return false;
          if (origin && row.taskId.startsWith("shared:") !== (origin === "shared")) return false;
          if (capability && String(row.capability || "") !== capability) return false;
          if (!needle) return true;
          const provenance = row.provenance || {};
          const haystack = [
            row.title, row.guide?.title, row.guide?.summary, row.display?.title, row.display?.summary, groupName(row.taskId), label(row.capability), label(row.language),
            ...array(row.sources), ...array(row.entrypoints),
            row.summary,
            row.whenToUse,
            row.taskId,
            row.bundleId,
            row.kind,
            row.capability,
            row.language,
            ...(Array.isArray(provenance.projects) ? provenance.projects : []),
            ...(Array.isArray(provenance.task_ids) ? provenance.task_ids : []),
          ]
            .filter(Boolean)
            .join("\n")
            .toLowerCase();
          return haystack.includes(needle);
        });
      }, [components, query, capability, origin, task, kind]);

      const grouped = React.useMemo(() => {
        const order = new Map((data?.tasks || []).map((task, index) => [task.taskId, index]));
        const groups = new Map();
        for (const row of filtered) {
          if (!groups.has(row.taskId)) groups.set(row.taskId, []);
          groups.get(row.taskId).push(row);
        }
        return [...groups.entries()].sort(
          (left, right) => (order.get(left[0]) ?? 9999) - (order.get(right[0]) ?? 9999),
        );
      }, [filtered, data]);

      const taskMeta = React.useMemo(() => {
        const map = new Map();
        for (const task of data?.tasks || []) map.set(task.taskId, task);
        return map;
      }, [data]);

      const withComponents = (data?.tasks || []).filter((task) => task.count > 0).length;
      React.useEffect(() => { if (selection && !filtered.includes(selection)) setSelection(null); }, [filtered, selection]);

      return h(
        React.Fragment, null,
        h(
          "div",
          { className: "cm-library__header" },
          h(
            "div",
            null,
            h("h1", { className: "cm-library__title" }, "组件中心"),
            h(
              "p",
              { className: "cm-library__subtitle" },
              `共性组件 ${components.filter(r => !isMigration(r)).length} 个 · 迁移组件 ${components.filter(isMigration).length} 个`,
            ),
          ),
          h(
            "div",
            { className: "cm-library__actions" },
            h(
              "button",
              {
                type: "button",
                className: "cm-library__button",
                "data-primary": "true",
                onClick: refresh, disabled: loading,
              },
              loading ? "读取中…" : "刷新",
            ),
          ),
        ),
        (data?.codemeepoConfigs?.length || data?.codemeepoRuns?.length) ? h(
          "details", { className: "cm-library__stat", style: { overflowWrap: "anywhere" } },
          h("summary", { style: { cursor: 'pointer' } }, "CodeMeepo · Python 迁移配置与记录"),
          h("p", { className: "cm-library__subtitle" }, "可用配置：", data.codemeepoConfigs.join("、") || "暂无",
            "。在当前会话发送：用 CodeMeepo 迁移项目 <项目名>，场景 <场景名>，配置 <配置名>。点击刷新查看最近 10 次运行。"),
          ...data.codemeepoRuns.map(run => h("details", { key: run.run_id, style: { marginTop: 8 } },
            h("summary", { style: { cursor: "pointer" } }, `${run.scenario} / ${run.task} · ${label(run.status)} · ${run.milestone || run.phase || run.reason || run.config_ref}`),
            h("div", null, `运行 ID：${run.run_id}`),
            h("div", null, `尝试：${run.attempts ?? run.attempt ?? 0} · 热经验：${run.hot_rules ?? 0} · 对齐回补：${run.parity_round ?? 0} · 缺口：${run.gaps ?? "未审计"}`),
            run.result && h("div", null, `结果：${run.result}`),
            h("div", null, `报告：reports/migrations/${run.scenario}/${run.task}/${run.run_id}/run.json`),
          )),
        ) : null,
        h(
          "div",
          { className: "cm-library__stats" },
          h(
            "div",
            { className: "cm-library__stat" },
            h("div", { className: "cm-library__stat-value" }, String(data?.total ?? 0)),
            h("div", { className: "cm-library__stat-label" }, "组件总数"),
          ),
          h(
            "div",
            { className: "cm-library__stat" },
            h("div", { className: "cm-library__stat-value" }, String(withComponents)),
            h("div", { className: "cm-library__stat-label" }, "来源库与任务"),
          ),
          h(
            "div",
            { className: "cm-library__stat" },
            h("div", { className: "cm-library__stat-value" }, String(capabilities.length)),
            h("div", { className: "cm-library__stat-label" }, "能力类型"),
          ),
        ),
        h(
          "div",
          { className: "cm-library__toolbar" },
          h("input", {
            className: "cm-library__search",
            type: "search",
            value: query,
            placeholder: "搜索组件、接口、来源文件或场景…",
            onChange: (event) => setQuery(event.target.value),
          }),
          h('select', { className: 'cm-library__select', value: kind, 'aria-label': '组件类型', onChange: e => setKind(e.target.value) },
            h('option', { value: '' }, '全部类型'), h('option', { value: 'general' }, '共性组件'), h('option', { value: 'migration' }, '迁移组件')),
          h("select", { className: "cm-library__select", value: origin, "aria-label": "组件来源",
              onChange: event => setOrigin(event.target.value) },
            h("option", { value: "" }, "全部来源"),
            h("option", { value: "local" }, "当前工作区"),
            h("option", { value: "shared" }, "共享组件库")),
          h(
            "select",
            {
              className: "cm-library__select",
              value: capability, "aria-label": "组件能力",
              onChange: (event) => setCapability(event.target.value),
            },
            h("option", { value: "" }, "全部能力"),
            ...capabilities.map((value) => h("option", { key: value, value }, label(value))),
          ),
          h(
            "span",
            { className: "cm-library__group-meta" },
            `显示 ${filtered.length} / ${components.length}`,
          ),
          task && button(`${groupName(task)} ×`, () => setTask('')),
          (kind || origin || capability || query) && button('重置筛选', () => { setOrigin(''); setKind(''); setCapability(''); setQuery(''); setTask(''); }),
        ),
        error ? h("div", { className: "cm-library__error" }, `读取失败：${error}`) : null,
        loading && !data ? h("div", { className: "cm-library__loading" }, "正在读取组件库…") : null,
        data && components.length === 0
          ? h(
              "div",
              { className: "cm-library__empty" },
              h("h3", null, "组件库中还没有可展示的组件"),
              h('p', null, '在当前会话中扫描项目，确认候选后抽取并发布组件，再点击刷新。'),
              copyControl('扫描当前仓库，只扫描不抽取，列出共性组件候选及来源文件。', '复制扫描指令'),
            )
          : null,
        data && components.length > 0 && filtered.length === 0
          ? h("div", { className: "cm-library__empty" }, h("p", null, "没有匹配的组件。"))
          : null,
        h(
          "div",
          { className: "cm-library__body", "data-detail": selection ? "true" : "false" },
          h(
            "div",
            { className: "cm-library__list" },
            ...grouped.map(([taskId, rows]) => {
              const meta = taskMeta.get(taskId) || {};
              return h(
                "section",
                { className: "cm-library__group", key: taskId },
                h(
                  "div",
                  { className: "cm-library__group-head" },
                  h("span", { className: "cm-library__group-title" }, groupName(taskId)),
                  h(
                    "span",
                    { className: "cm-library__group-meta" },
                    `${rows.length} 个组件` +
                      (meta.published === false ? " · 未发布" : "") +
                      (meta.status ? ` · ${label(meta.status)}` : "") +
                      (meta.generatedAt ? ` · ${shortDate(meta.generatedAt)}` : ""),
                  ),
                ),
                h(
                  "div",
                  { className: "cm-library__grid" },
                  ...rows.map((row) =>
                    h(
                      "button",
                      {
                        key: `${row.taskId}/${row.bundleId}`,
                        type: "button",
                        className: "cm-library__card",
                        "data-active":
                          selection &&
                          selection.taskId === row.taskId &&
                          selection.bundleId === row.bundleId,
                        onClick: () =>
                          setSelection(row === selection ? null : row),
                      },
                      h("div", { className: "cm-library__card-title" }, row.display?.title || row.guide?.title || row.title),
                      row.entrypoints?.length > 0 && h('code', { className: 'cm-note' }, row.entrypoints.slice(0, 2).join(' · ')),
                      h(
                        "div",
                        { className: "cm-library__badges" },
                        badge(isMigration(row) ? '迁移组件' : '共性组件', 'kind'),
                        badge(label(row.capability)), badge(label(row.language)),
                        row.missingLock ? badge('历史库 · 缺少校验锁', 'unpublished') : row.published && badge('✓ 已发布', 'selected'),
                        row.display ? badge("本地文案") : row.guide && badge("中文导读"),
                        row.selected ? badge("已选", "selected") : null,
                        row.published === false ? badge("未发布", "unpublished") : null,
                      ),
                      h(
                        "p",
                        { className: "cm-library__card-excerpt" },
                        row.display?.summary || row.guide?.summary || row.summary || row.whenToUse || "暂无摘要",
                      ),
                      h(
                        "div",
                        { className: "cm-library__meta" },
                        synopsis(row) || groupName(row.taskId),
                      ),
                    ),
                  ),
                ),
              );
            }),
          ),
          h(ComponentDetail, {
            key: selection && `${selection.taskId}/${selection.bundleId}`, scope, selection,
            save: display => {
              const updated = { ...selection, display };
              setData({ ...data, components: components.map(r => r === selection ? updated : r) });
              setSelection(updated);
            },
            onClose: () => setSelection(null),
          }),
        ),
      );
    }

    class LibraryErrorBoundary extends React.Component {
      constructor(props) {
        super(props);
        this.state = { error: null };
      }

      static getDerivedStateFromError(error) {
        return { error };
      }

      componentDidCatch(error, info) {
        console.error("component-method-console: 组件中心页面渲染失败", error, info);
      }

      render() {
        if (this.state.error) {
          return h(
            "div",
            { className: "cm-library" },
            h("div", { className: "cm-library__title" }, "组件中心页面渲染失败"),
            h(
              "pre",
              { className: "cm-library__pre" },
              String((this.state.error && this.state.error.stack) || this.state.error),
            ),
          );
        }
        return this.props.children;
      }
    }

    function LibraryPageSafe({ useSessions }) {
      const sessionId = useSessions(state => Object.values(state.byId).find(row => row.retainedBy.mainView > 0)?.id);
      if (!sessionId) return h("div", { className: "cm-library" }, "请先在 DSH 工作区打开会话");
      return h(LibraryErrorBoundary, { key: sessionId }, h(ConsolePage, { sessionId }));
    }

    function resultValue(props) {
      const value = props && (props.value !== undefined ? props.value : props.result);
      if (value && typeof value === "object" && value.value !== undefined) return value.value;
      return value;
    }

    function StageToolView(props) {
      const value = resultValue(props) || {};
      const stage = value.stage ?? (props && props.block && props.block.input && props.block.input.stage);
      const status = value.status ?? (props && props.block && props.block.status);
      return h(
        "div",
        { className: "cm-tool" },
        h(
          "div",
          { className: "cm-tool__title" },
          `组件任务阶段 · ${String(stage ?? "?")} · ${String(status ?? "?")}`,
        ),
        h("pre", { className: "cm-tool__pre" }, JSON.stringify(value, null, 2)),
      );
    }

    function SubmissionToolView(props) {
      const value = resultValue(props) || {};
      const ok = value.ok === true;
      return h(
        "div",
        { className: "cm-tool" },
        h(
          "div",
          { className: "cm-tool__title" },
          ok ? "提交已通过校验" : `提交被拒绝${value.error ? `：${value.error}` : ""}`,
        ),
        h("pre", { className: "cm-tool__pre" }, JSON.stringify(value, null, 2)),
      );
    }

    function TurnTail(props) {
      const sessionId = props && props.sessionId;
      const [result, setResult] = React.useState(null);
      React.useEffect(() => {
        if (!sessionId) return undefined;
        let cancelled = false;
        api(`/sessions/${encodeURIComponent(sessionId)}/result?sessionId=${encodeURIComponent(sessionId)}`)
          .then((payload) => {
            if (!cancelled) setResult(payload);
          })
          .catch(() => {
            if (!cancelled) setResult(null);
          });
        return () => {
          cancelled = true;
        };
      }, [sessionId]);
      const value = result || resultValue(props);
      if (!value || typeof value !== "object") return null;
      const usage = value.componentUsage !== undefined ? value.componentUsage : value.component_usage;
      if (!value.status && !usage && !value.patch) return null;
      return h(
        "div",
        { className: "cm-tool" },
        h(
          "div",
          { className: "cm-library__badges" },
          h("span", { className: "cm-tool__title" }, "组件任务结果"),
          h(
            "span",
            { className: "cm-library__badge", "data-tone": statusClass(value.status) },
            value.status || "未知",
          ),
        ),
        value.patch ? h("div", { className: "cm-library__meta" }, String(value.patch)) : null,
        usage
          ? h(
              "div",
              { className: "cm-library__meta" },
              `使用组件：${Array.isArray(usage) ? usage.length : "已记录"}`,
            )
          : null,
      );
    }

    function RuntimeSettings() {
      const [runtime, setRuntime] = React.useState(null);
      const [error, setError] = React.useState("");
      React.useEffect(() => {
        api("/runtime")
          .then(setRuntime)
          .catch((exc) => setError(String(exc.message || exc)));
      }, []);
      return h(
        "section",
        null,
        h("h3", null, "组件中心运行时"),
        error ? h("div", { className: "cm-tool__error" }, error) : null,
        h("pre", { className: "cm-tool__pre" }, JSON.stringify(runtime, null, 2)),
      );
    }

    function apply(ctx) {
      ensureStyles();

      ctx.effect(
        () =>
          ctx.slots.inject("main", () =>
            ctx.slots.register(
              {
                name: "main",
                key: PANEL_ID,
                locale: NS,
              },
              LibraryPageSafe,
            ),
          ),
        "component-method-console: 组件中心主页面",
      );

      ctx.effect(
        () =>
          ctx.slots.inject("sidebar.panellist", () =>
            ctx.slots.register(
              {
                name: "sidebar.panellist",
                id: PANEL_ID,
                order: 20,
                label: () => "组件中心",
                locale: NS,
              },
              LibraryIcon,
            ),
          ),
        "component-method-console: 组件中心左侧入口",
      );

      ctx.effect(
        () =>
          ctx.slots.inject("tool.call.toolview", () =>
            ctx.slots.register(
              {
                name: "tool.call.toolview",
                key: "component_run_stage",
                locale: NS,
              },
              StageToolView,
            ),
          ),
        "component-method-console: 阶段工具卡片",
      );

      ctx.effect(
        () =>
          ctx.slots.inject("tool.call.toolview", () =>
            ctx.slots.register(
              {
                name: "tool.call.toolview",
                key: "component_check_submission",
                locale: NS,
              },
              SubmissionToolView,
            ),
          ),
        "component-method-console: 提交工具卡片",
      );

      ctx.effect(
        () =>
          ctx.slots.inject("conversation.chat.turnTail", () =>
            ctx.slots.register(
              {
                name: "conversation.chat.turnTail",
                id: "component-method-result",
                locale: NS,
                inject: (sessionId) => ({ sessionId }),
              },
              TurnTail,
            ),
          ),
        "component-method-console: 回合结果卡片",
      );

      ctx.effect(
        () =>
          ctx.slots.inject("settings.section", () =>
            ctx.slots.register(
              {
                name: "settings.section",
                id: "component-method-runtime",
                order: 90,
                label: () => "组件中心",
                locale: NS,
              },
              RuntimeSettings,
            ),
          ),
        "component-method-console: 运行时设置",
      );
    }

    const inject = ["slots", "locale"];

    exports.apply = apply;
    exports.inject = inject;
    exports.PANEL_ID = PANEL_ID;
    return module.exports;
  },
});
