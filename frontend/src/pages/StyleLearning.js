import React, { useState } from 'react';
import { Dialog, DialogContent, DialogTitle } from '@mui/material';
import {
  Add,
  Close,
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
  const [scope, setScope] = useState('auto');
  const [note, setNote] = useState('');
  const [sample, setSample] = useState('');
  const [text, setText] = useState(initial === 'edit' ? original : null);
  const [key, setKey] = useState('');
  const [loading, setLoading] = useState(false);
  const [failure, setFailure] = useState('');
  const editing = kind === 'edit' || kind === 'rewrite';
  const preview = kind === 'rewrite' && text === null;
  const shared = scope === 'genre' || scope === 'personal';
  const cast = Object.keys(book.state.bible?.cast || {});
  const locked = busy || loading;
  const title = target
    ? actions.find((a) => a[0] === kind)[1] + ' · ' + targetName(target.paragraph, target.paragraphEnd)
    : '添加文风偏好';

  async function submit(event) {
    event.preventDefault();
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
            {kind === 'note' ? '文风建议' : preview ? '本次重写要求（选填）' : '想让主笔记住什么（选填）'}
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
                学习范围
                <select value={scope} onChange={(e) => setScope(e.target.value)}>
                  <option value="auto">自动判断</option>
                  <option value="book">仅限本书</option>
                  <option value="genre">同题材 · {book.meta.genre}</option>
                  <option value="personal">所有作品</option>
                  {cast.map((n) => (
                    <option key={n} value={'person:' + n}>
                      人物 · {n}
                    </option>
                  ))}
                </select>
              </label>
              {shared ? (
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
            disabled={locked || (!preview && editing && (!text.trim() || text.trim() === original.trim()))}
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

export function StyleReader(props) {
  const { book, current, chapter, busy, onFeedback } = props;
  const [selected, setSelected] = useState(null);
  const [anchor, setAnchor] = useState(null);
  const [dialog, setDialog] = useState(null);
  const parts = chapter.text.split(/\n+/).filter((s) => s.trim());
  const source = chapter.source || current;
  const rows = (book.style?.items || []).filter(
    (r) => r.enabled && r.chapter === current && r.anchor === source,
  );
  const clear = () => {
    setSelected(null);
    setAnchor(null);
  };

  function toolbar(start, end = start) {
    const multi = start >= 0 && end > start;
    const target = {
      chapter: current,
      paragraph: start,
      ...(multi ? { paragraphEnd: end } : {}),
      source,
    };
    const marked = rows
      .filter((r) => r.paragraph === start && (r.paragraph_end ?? r.paragraph) === end)
      .map((r) => r.kind);
    return (
      <div className="wh-reactions" role="group" aria-label={targetName(start, end) + '反馈'}>
        <span>
          {targetName(start, end)}
          {multi ? ' · 已选多段' : ''}
        </span>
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
                      original:
                        start === -1 ? chapter.text : parts.slice(start, end + 1).join('\n'),
                    })
              }
            >
              <Icon />
              <span>{label}</span>
            </button>
          );
        })}
        {start !== -1 && (
          <button aria-label="收起" onClick={clear}>
            <Close />
          </button>
        )}
      </div>
    );
  }
  function select(i, extend) {
    if (extend && anchor !== null) {
      setSelected({ start: Math.min(anchor, i), end: Math.max(anchor, i) });
      return;
    }
    if (selected && selected.start === i && selected.end === i) {
      clear();
      return;
    }
    setAnchor(i);
    setSelected({ start: i, end: i });
  }
  const inRange = (i) => selected && i >= selected.start && i <= selected.end;
  return (
    <>
      <div className="wh-reader-feedback">
        {toolbar(-1)}
        <span>点击段落可单独反馈；按住 Shift 再点另一段，可选中连续多段一起反馈或改稿。{catalogHint(props.catalog)}</span>
      </div>
      {parts.map((line, i) => (
        <React.Fragment key={i}>
          <p
            className="wh-selectable"
            role="button"
            tabIndex={0}
            aria-expanded={inRange(i)}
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
                select(i, true);
                return;
              }
              if (!window.getSelection()?.toString()) select(i, false);
            }}
          >
            {line}
          </p>
          {selected && selected.end === i && toolbar(selected.start, selected.end)}
        </React.Fragment>
      ))}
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
      <h3>反馈记录 · {items.filter((r) => r.enabled).length} 条生效</h3>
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
              第 {r.number} 章　{r.title} · {targetName(r.paragraph, r.paragraph_end)}
            </div>
          )}
          {r.original && <blockquote className="wh-style-quote">{r.original}</blockquote>}
          {r.revised && <blockquote className="wh-style-quote wh-after">改为　{r.revised}</blockquote>}
          {r.note && <p>{r.note}</p>}
          <div className="wh-hint">
            {!r.enabled
              ? '已停用，后续写作不再引用。'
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
