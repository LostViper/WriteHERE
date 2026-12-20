import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Dialog, DialogContent, DialogTitle } from '@mui/material';
import {
  Add,
  Close,
  ChecklistOutlined,
  ThumbUpOutlined,
  ThumbDownOutlined,
  BookmarkBorder,
  EditOutlined,
  RateReviewOutlined,
  AutoFixHighOutlined,
  Tune,
} from '@mui/icons-material';
import { serialRequest } from '../utils/api';
import './StyleLearning.css';

const actions = [
  ['like', '喜欢', ThumbUpOutlined],
  ['dislike', '不喜欢', ThumbDownOutlined],
  ['star', '收藏', BookmarkBorder],
  ['note', '批注', RateReviewOutlined],
  ['edit', '改稿', EditOutlined],
  ['rewrite', '重写', AutoFixHighOutlined],
];
const targetName = (index, end) =>
  index === -1
    ? '整章'
    : end !== null && end !== undefined && end !== index
      ? '第 ' + (index + 1) + '–' + (end + 1) + ' 段'
      : '第 ' + (index + 1) + ' 段';

function FeedbackDialog({ book, catalog, busy, error, onFeedback, onClose, target, original, initial }) {
  const [kind, setKind] = useState(initial);
  const [scope, setScope] = useState(target && initial === 'note' ? 'version' : 'auto');
  const [note, setNote] = useState('');
  const [sample, setSample] = useState('');
  const [text, setText] = useState(initial === 'edit' ? original : null);
  const [key, setKey] = useState('');
  const [loading, setLoading] = useState(false);
  const [failure, setFailure] = useState('');
  const editing = kind === 'edit' || kind === 'rewrite';
  const preview = kind === 'rewrite' && text === null;
  const shared = scope === 'genre' || scope === 'personal';
  const needsUpgrade = scope === 'version' && !book.style?.versionNotes;
  const cast = Object.keys(book.state.bible?.cast || {});
  const locked = busy || loading;
  const title = target
    ? actions.find((a) => a[0] === kind)[1] + ' · ' + targetName(target.paragraph, target.paragraphEnd)
    : '添加文风偏好';

  async function submit(event) {
    event.preventDefault();
    if (needsUpgrade) return;
    setFailure('');
    if (preview) {
      setLoading(true);
      try {
        const result = await serialRequest('/' + book.id + '/rewrite', {
          ...target,
          note,
          key,
          revision: book.revision,
          settingsVersion: catalog.preferences.version,
        });
        setKey('');
        setText(result.text);
      } catch (e) {
        setFailure(e.response?.data?.error || '请求失败，请检查模型服务。');
      } finally {
        setLoading(false);
      }
      return;
    }
    const ok = await onFeedback({
      ...target,
      kind,
      note,
      ...(editing ? { text } : {}),
      ...(!target && kind !== 'note' ? { sample } : {}),
      ...(scope.startsWith('person:') ? { scope: 'character', person: scope.slice(7) } : { scope }),
    });
    if (ok) onClose();
  }
  return (
    <Dialog open fullWidth maxWidth="sm" className="wh-modal" onClose={locked ? undefined : onClose}>
      <DialogTitle>
        {title}
        <button disabled={locked} onClick={onClose} aria-label="关闭">
          <Close />
        </button>
      </DialogTitle>
      <DialogContent>
        <form onSubmit={submit}>
          {!target && (
            <>
              <label>
                反馈类型
                <select value={kind} onChange={(e) => setKind(e.target.value)}>
                  <option value="note">写作建议</option>
                  <option value="star">正面范例</option>
                  <option value="dislike">反面范例</option>
                </select>
              </label>
              {kind !== 'note' && (
                <label>
                  示例原文
                  <textarea
                    rows={5}
                    required
                    maxLength={3000}
                    value={sample}
                    onChange={(e) => setSample(e.target.value)}
                    placeholder="粘贴一段有代表性的文字"
                  />
                </label>
              )}
            </>
          )}
          {target && kind !== 'edit' && <blockquote className="wh-style-quote">{original}</blockquote>}
          {editing && !preview && (
            <>
              <label>
                {kind === 'edit' ? '修改正文' : '改稿预览 · 可继续编辑'}
                <textarea
                  rows={
                    target.paragraph === -1 || (target.paragraphEnd ?? target.paragraph) > target.paragraph
                      ? 10
                      : 6
                  }
                  required
                  maxLength={20000}
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                />
              </label>
              <p>
                保存后会生成可回退的修文版本，保留后续章节。仅用于调整表达，已有剧情摘要和人物记忆不会改写。
              </p>
            </>
          )}
          <label>
            {kind === 'note'
              ? target
                ? '批注内容'
                : '文风建议'
              : preview
                ? '本次重写要求（选填）'
                : '改稿说明（选填）'}
            <textarea
              rows={3}
              maxLength={1200}
              required={kind === 'note'}
              value={note}
              disabled={loading}
              onChange={(e) => setNote(e.target.value)}
              placeholder="比如，让陆五先算一算误工的损失，再开口反对。少写旁白替他解释。"
            />
          </label>
          {preview ? (
            <>
              {!catalog.configured && (
                <label>
                  临时 API Key
                  <input
                    type="password"
                    required
                    autoComplete="off"
                    value={key}
                    onChange={(e) => setKey(e.target.value)}
                  />
                </label>
              )}
              <p>
                主笔将把原文、相邻段落和写作要求{catalog.preferences.autoStyle ? '及相关文风经验' : ''}发给{' '}
                {catalog.provider}，按服务方计费。采纳后才会写入书库。
              </p>
            </>
          ) : (
            <>
              <label>
                适用范围
                <select value={scope} onChange={(e) => setScope(e.target.value)}>
                  {target && <option value="version">仅此版</option>}
                  {(!target || kind !== 'note') && <option value="auto">自动判断</option>}
                  <option value="book">本书长期偏好</option>
                  <option value="genre">同题材 · {book.meta.genre}</option>
                  <option value="personal">所有作品</option>
                  {cast.map((n) => (
                    <option key={n} value={'person:' + n}>
                      人物 · {n}
                    </option>
                  ))}
                </select>
              </label>
              {needsUpgrade ? (
                <p className="wh-warning" role="alert">
                  当前后端尚不支持「仅此版」。请重启工坊并刷新页面后再保存。
                </p>
              ) : scope === 'version' ? (
                <p>只在对应的正文版本上显示，不参与文风学习。切回该版本时仍可查看。</p>
              ) : shared ? (
                <p>其他适用作品可使用这条批注和提炼的建议。请避免在批注里写入本书专属情节。</p>
              ) : (
                scope === 'auto' && (
                  <p>点名一位人物时只用于该人物。其他反馈用于本书，多部作品重复的写法可归纳为跨书倾向。</p>
                )
              )}
            </>
          )}
          {(failure || error) && (
            <p className="wh-warning" role="alert">
              {failure || error}
            </p>
          )}
          <button
            className="wh-primary"
            disabled={
              locked ||
              needsUpgrade ||
              (!preview && editing && (!text.trim() || text.trim() === original.trim()))
            }
          >
            {loading
              ? '主笔正在改写…'
              : preview
                ? '生成改稿'
                : kind === 'rewrite'
                  ? '采纳改稿'
                  : kind === 'edit'
                    ? '保存修文'
                    : '保存反馈'}
          </button>
        </form>
      </DialogContent>
    </Dialog>
  );
}

const paragraphs = (text) => text.split(/\n+/).filter((line) => line.trim());

function readerMarks(items, current, source, parts) {
  const starts = new Map();
  const covered = new Set();
  for (const row of items) {
    if (!row.enabled || row.chapter !== current || row.anchor !== source) continue;
    const start = row.paragraph;
    let end = row.paragraph_end ?? start;
    if (start >= 0 && (row.kind === 'edit' || row.kind === 'rewrite')) {
      // The stored range belongs to the old draft. A long revision may only have an excerpt.
      const lines = paragraphs(row.revised);
      if (!lines.length || !lines.every((s, j) => parts[start + j] === s)) continue;
      end = start + lines.length - 1;
    }
    if (!starts.has(start)) starts.set(start, []);
    starts.get(start).push({ ...row, start, end });
    for (let i = start; i <= end; i++) covered.add(i);
  }
  return { starts, covered };
}

export function StyleReader(props) {
  const { book, current, chapter, busy, onFeedback } = props;
  const [range, setRange] = useState(null);
  const [dialog, setDialog] = useState(null);
  const parts = useMemo(() => paragraphs(chapter.text), [chapter.text]);
  const source = chapter.source || current;
  const { starts, covered } = useMemo(
    () => readerMarks(book.style?.items || [], current, source, parts),
    [book.style?.items, current, source, parts],
  );
  const start = range && Math.min(range.anchor, range.focus);
  const end = range && Math.max(range.anchor, range.focus);
  const dock = useRef(null);
  const active = useRef(null);

  useEffect(() => {
    if (!range || dialog) return;
    const cancel = (event) => {
      if (event.key === 'Escape') setRange(null);
    };
    window.addEventListener('keydown', cancel);
    return () => window.removeEventListener('keydown', cancel);
  }, [range, dialog]);

  useLayoutEffect(() => {
    if (!dock.current || !active.current) return;
    const rect = active.current.getBoundingClientRect();
    const top = dock.current.getBoundingClientRect().top - 14;
    if (rect.bottom > top && rect.top > 14 && rect.top < window.innerHeight) {
      window.scrollBy(0, Math.min(rect.bottom - top, rect.top - 14));
    }
  }, [range]);

  function select(i, shift) {
    if (range && range.anchor >= 0 && (shift || range.multi)) {
      setRange({ anchor: range.anchor, focus: i, multi: range.multi });
    } else if (start === i && end === i) {
      setRange(null);
    } else {
      setRange({ anchor: i, focus: i });
    }
  }

  function showMark(mark) {
    setRange({ anchor: mark.start, focus: mark.end, showNotes: true });
  }

  function marker(i) {
    const marks = starts.get(i);
    if (!marks) return null;
    const first = marks.find((r) => r.kind === 'note') || marks[0];
    const Icon = actions.find(([kind]) => kind === first.kind)?.[2] || RateReviewOutlined;
    const label = '查看' + targetName(i) + '的反馈（' + marks.length + ' 条）';
    return (
      <button
        className="wh-note-marker"
        aria-label={label}
        title={label}
        aria-expanded={!!range?.showNotes && start === i}
        onClick={() => (range?.showNotes && start === i ? setRange(null) : showMark(first))}
      >
        {marks.length > 1 ? <span>{marks.length}</span> : <Icon />}
      </button>
    );
  }

  function toolbar(from, to = from) {
    const target = {
      chapter: current,
      paragraph: from,
      ...(to > from ? { paragraphEnd: to } : {}),
      source,
    };
    const marked = (starts.get(from) || []).filter((r) => r.end === to).map((r) => r.kind);
    return (
      <div className="wh-reactions" role="group" aria-label={targetName(from, to) + '反馈'}>
        {from === -1 && <span>整章</span>}
        {actions.map(([kind, label, Icon]) => {
          const direct = ['like', 'dislike', 'star'].includes(kind);
          return (
            <button
              key={kind}
              aria-label={label}
              title={label}
              aria-pressed={direct || kind === 'note' ? marked.includes(kind) : undefined}
              disabled={busy || (book.running && ['edit', 'rewrite'].includes(kind))}
              onClick={() =>
                direct
                  ? onFeedback({ ...target, kind })
                  : setDialog({
                      initial: kind,
                      target,
                      original: from === -1 ? chapter.text : parts.slice(from, to + 1).join('\n'),
                    })
              }
            >
              <Icon />
              <span>{label}</span>
            </button>
          );
        })}
      </div>
    );
  }

  return (
    <>
      <div className="wh-reader-feedback">
        {toolbar(-1)}
        {marker(-1)}
        <span>
          点首段，选「多选」，再点末段。<span className="wh-shift-tip">也可按住 Shift 点末段。</span>
          {book.style?.versionNotes ? '批注默认仅此版。' : '重启工坊后可使用版本批注。'}
        </span>
      </div>
      {parts.map((line, i) => (
        <div
          className="wh-reader-line"
          key={i}
          ref={i === (range?.showNotes ? start : range?.focus) ? active : null}
        >
          <p
            className={'wh-selectable' + (covered.has(i) ? ' wh-annotated' : '')}
            role="button"
            tabIndex={0}
            aria-pressed={!!range && i >= start && i <= end}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                select(i, e.shiftKey);
              }
            }}
            onClick={(e) => {
              if (e.shiftKey) {
                e.preventDefault();
                window.getSelection()?.removeAllRanges();
              }
              if (!window.getSelection()?.toString()) select(i, e.shiftKey);
            }}
          >
            {line}
          </p>
          {marker(i)}
        </div>
      ))}
      {range && (
        <div className="wh-selection-dock" ref={dock}>
          <div className="wh-selection-head">
            <span aria-live="polite">
              <strong>{targetName(start, end)}</strong>
              {end > start ? ' · 共 ' + (end - start + 1) + ' 段' : range.multi && ' · 再点末段'}
            </span>
            {start !== -1 && (
              <button
                aria-label="多选"
                aria-pressed={!!range.multi}
                onClick={() =>
                  setRange({
                    anchor: range.anchor,
                    focus: range.multi ? range.anchor : range.focus,
                    multi: !range.multi,
                  })
                }
              >
                <ChecklistOutlined />
                多选
              </button>
            )}
            <button aria-label="取消选择" title="取消选择" onClick={() => setRange(null)}>
              <Close />
            </button>
          </div>
          {range.showNotes && starts.has(start) && (
            <div className="wh-inline-notes">
              {starts.get(start).map((r) => (
                <button key={r.id} aria-pressed={r.end === end} onClick={() => showMark(r)}>
                  <strong>
                    {r.label || actions.find(([kind]) => kind === r.kind)?.[1]} · {targetName(start, r.end)}
                  </strong>
                  {r.note && <span>{r.note}</span>}
                </button>
              ))}
            </div>
          )}
          {start !== -1 && toolbar(start, end)}
        </div>
      )}
      {dialog && <FeedbackDialog {...props} {...dialog} onClose={() => setDialog(null)} />}
    </>
  );
}

function catalogHint(catalog) {
  return catalog.preferences.autoStyle ? '下次写作自动学习。' : '当前仅本地记录。';
}

const filters = {
  全部: [],
  正例: ['like', 'star'],
  反例: ['dislike'],
  批注: ['note'],
  改稿: ['edit', 'rewrite'],
};

export function StylePanel(props) {
  const { book, catalog, busy, onFeedback, onSettings } = props;
  const { items = [], patterns = [], reports = [] } = book.style || {};
  const [adding, setAdding] = useState(false);
  const [filter, setFilter] = useState('全部');
  const [limit, setLimit] = useState(15);
  const auto = catalog.preferences.autoStyle;
  const visible = items.filter((r) => filter === '全部' || filters[filter].includes(r.kind));
  return (
    <div className="wh-notes wh-style">
      <div className="wh-style-row">
        <h2>文风学习</h2>
        <button onClick={onSettings}>
          <Tune />
          {auto ? '自动学习已开启' : '自动学习已关闭'}
        </button>
      </div>
      <p className="wh-hint">
        {auto
          ? '阅读时给喜欢的段落点个赞，或直接改一句。下次写作会提炼新反馈，主笔按场景参考，文风审稿逐章检查，每五章复盘一次。'
          : '反馈保存在本地。可在设置的「写作默认值」中重新开启自动学习。'}
      </p>
      <button className="wh-primary" onClick={() => setAdding(true)}>
        <Add />
        添加建议或范例
      </button>
      <h3>写法倾向</h3>
      <p className="wh-hint">
        同一处反馈只计一次。至少三处证据且倾向一致时才会作为稳定偏好。相反的反馈会降低权重。
      </p>
      {patterns.length > 0 ? (
        <div className="wh-trends">
          {patterns.map((x, i) => (
            <div key={i}>
              <span>{x.scopeLabel}</span>
              <strong>
                {x.score > 0 ? '偏爱' : '慎用'}
                {x.trait}
              </strong>
              <span>
                {x.count} 处 · {x.stable ? '稳定' : '观察中'}
              </span>
            </div>
          ))}
        </div>
      ) : (
        <p>还没有识别出重复的写法。你写下的建议也会单独保留。</p>
      )}
      <h3>创作复盘</h3>
      {reports.length ? (
        reports.map((r, i) => (
          <details key={r.number} open={i === 0}>
            <summary>第 {r.number} 章 · 阶段回顾</summary>
            <p>{r.body}</p>
          </details>
        ))
      ) : (
        <p className="wh-hint">完成第 5、10、15 章等章节时自动生成。复盘只供后续写作参考。</p>
      )}
      <h3>反馈记录 · 共 {items.length} 条</h3>
      <div className="wh-style-filters">
        {Object.keys(filters).map((f) => (
          <button
            key={f}
            aria-pressed={f === filter}
            onClick={() => {
              setFilter(f);
              setLimit(15);
            }}
          >
            {f}
          </button>
        ))}
      </div>
      {visible.length === 0 && <p className="wh-hint">暂无这类记录。</p>}
      {visible.slice(0, limit).map((r) => (
        <div key={r.id} className="wh-evidence">
          <div className="wh-style-row">
            <strong>
              {r.label} · {r.scopeLabel}
            </strong>
            {r.book === book.id ? (
              <button disabled={busy} onClick={() => onFeedback({ kind: 'toggle', id: r.id })}>
                {r.enabled ? '停用' : '重新启用'}
              </button>
            ) : (
              <span>来自《{r.sourceBook}》</span>
            )}
          </div>
          {r.number && (
            <div className="wh-hint">
              第 {r.number} 章　{r.title} · 正文版本 {r.anchor} · {targetName(r.paragraph, r.paragraph_end)}
            </div>
          )}
          {r.original && <blockquote className="wh-style-quote">{r.original}</blockquote>}
          {r.revised && <blockquote className="wh-style-quote wh-after">改为　{r.revised}</blockquote>}
          {r.note && <p>{r.note}</p>}
          <div className="wh-hint">
            {!r.enabled
              ? '已停用，后续写作不再引用。'
              : r.scope === 'version'
                ? '仅在对应版本显示，不参与文风学习。'
                : r.rule
                  ? '提炼建议　' + r.rule
                  : r.book !== book.id
                    ? '等待原书提炼。'
                    : catalogHint(catalog)}
          </div>
        </div>
      ))}
      {visible.length > limit && <button onClick={() => setLimit(limit + 15)}>显示更多记录</button>}
      {adding && (
        <FeedbackDialog
          {...props}
          initial="note"
          onClose={() => {
            setAdding(false);
            setFilter('全部');
          }}
        />
      )}
    </div>
  );
}
