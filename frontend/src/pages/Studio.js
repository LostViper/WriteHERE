import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Dialog, DialogContent, DialogTitle, Snackbar } from '@mui/material';
import {
  Add,
  ArrowBack,
  ArrowForward,
  AutoStoriesOutlined,
  Check,
  Close,
  DownloadOutlined,
  History,
  MenuBookOutlined,
  EditOutlined,
  Pause,
  Tune,
  Notes,
  AccountTreeOutlined,
  KeyboardArrowDown,
  ChevronRight,
  BookmarkBorder,
  LibraryBooksOutlined,
  SettingsOutlined,
  StyleOutlined,
} from '@mui/icons-material';
import { manuscriptURL, serialRequest } from '../utils/api';
import './Studio.css';
import StudioSettings from './StudioSettings';
import StudioArchive from './StudioArchive';
import { defaultService, modelRoute } from './StudioModels';
import { StyleReader, StylePanel } from './StyleLearning';

function Wheel() {
  return (
    <svg aria-hidden="true" viewBox="0 0 240 175" fill="none" stroke="currentColor" className="wh-wheel">
      <g transform="translate(132 96) rotate(-7)">
        {[12, 17, 64, 68, 73, 84].map((r) => (
          <circle key={r} r={r} strokeWidth={r === 68 ? 2 : 0.7} />
        ))}
        {Array.from({ length: 24 }, (_, i) => (
          <g key={i} transform={'rotate(' + 15 * i + ')'}>
            <path d="M0 -73l-4 -13h9l-1 13m-2 -1l-2 -10" strokeWidth=".8" />
            {i % 2 === 0 && <path d="M-2 -16L-3 -64H3L2 -16M0 -18V-62" />}
          </g>
        ))}
        <path d="M0 -95V95M-116 0H109" strokeDasharray="4 4" strokeWidth=".65" />
        <path d="M-6 -6h12v12H-6zM-6 6l-29 74m44 -74l30 74M-3 7l-26 73M6 8l26 72" />
      </g>
      <path
        d="M10 143h28l9 -8 12 9m-49 6h50m106 3h83m-66 4h37M6 164H232M36 67h17m-9 -9v18M220 42h10m-5 -5v10"
        strokeWidth=".8"
      />
    </svg>
  );
}

function Choice({ book, act, busy }) {
  const card = book.state.decision;
  const [selection, select] = useState(null);
  const [note, setNote] = useState('');
  const canSample = book.id === 'tang' && book.state.choices.length === 0 && !note.trim();
  const [sample, setSample] = useState(true);
  return (
    <section className="wh-box wh-decision">
      <div className="wh-label">
        <AccountTreeOutlined /> 作者决策 <span>待选择</span>
      </div>
      <h3>{card.question}</h3>
      <p>{card.context}</p>
      {card.options.map((opt, i) => (
        <button
          key={i}
          aria-pressed={selection === i}
          className="wh-opt"
          onClick={() => select(selection === i ? null : i)}
        >
          <b>{String.fromCharCode(65 + i)}</b>
          <div>
            <strong>{opt.label}</strong>
            <p>{opt.cost}</p>
          </div>
        </button>
      ))}
      <details>
        <summary>总编建议</summary>
        <p>{card.recommendation}</p>
      </details>
      <textarea
        aria-label="补充或自定方向"
        maxLength={2000}
        placeholder="补充条件，或写下自己的方向…"
        value={note}
        onChange={(e) => setNote(e.target.value)}
        rows={2}
      />
      {canSample && (
        <label className="wh-tick">
          <input type="checkbox" checked={sample} onChange={(e) => setSample(e.target.checked)} />{' '}
          接读对应的预写样章 · 无需密钥
        </label>
      )}
      <button
        className="wh-primary"
        disabled={busy || (selection === null && !note.trim())}
        onClick={() => act('decide', { index: selection, note, sample: canSample && sample })}
      >
        {canSample && sample ? '确认并读下一章' : '保存决定'} <ArrowForward />
      </button>
    </section>
  );
}

function Studio() {
  const [catalog, setCatalog] = useState(null);
  const [book, setBook] = useState(null);
  const [current, setCurrent] = useState(null);
  const [chapter, setChapter] = useState(null);
  const [textRevision, setTextRevision] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState('text');
  const [modal, setModal] = useState('');
  const [font, setFont] = useState(18);
  const [model, setModel] = useState('');
  const [count, setCount] = useState(3);
  const [length, setLength] = useState(2500);
  const [restoring, setRestoring] = useState(null);
  const [settingsTab, setSettingsTab] = useState(null);
  const [savedNotice, setSavedNotice] = useState(false);

  const applyPreferences = (prefs) => {
    setModel(defaultService(prefs).model || prefs.model);
    setCount(prefs.count);
    setLength(prefs.length);
    setFont(prefs.font);
  };
  const saveSettings = (prefs) => {
    const fallback = defaultService(prefs);
    setCatalog((prev) => ({
      ...prev,
      model: fallback.model || prefs.model,
      provider: new URL(fallback.endpoint).hostname,
      configured: fallback.configured,
      preferences: prefs,
    }));
    applyPreferences(prefs);
    setSettingsTab(null);
    setSavedNotice(true);
  };

  const lineage = (b) => {
    const map = new Map(b.versions.map((v) => [v.id, v]));
    const path = [];
    for (let v = map.get(b.head); v; v = map.get(v.parent)) path.push(v);
    return path.reverse();
  };
  const versions = book ? lineage(book) : [];
  const chapters = versions.filter((v) => v.kind === '章节');
  const position = chapters.findIndex((v) => v.id === current);
  const path = book ? '/' + book.id : '';
  const running = book?.running;
  const locked = busy || running;
  const message = (e) => e.response?.data?.error || '暂时无法连接书库，请检查后端服务。';
  const open = (name) => {
    setError('');
    if (name === '自动续写' || name === '生成开书提案') {
      setCount(catalog.preferences.count);
      setLength(catalog.preferences.length);
      setModel(defaultService(catalog.preferences).model || catalog.preferences.model);
    }
    setModal(name);
  };
  const showChapter = (id) => {
    setCurrent(id);
    setTab('text');
    window.scrollTo({ top: 0 });
  };
  const load = async (id) => {
    setBusy(true);
    setError('');
    try {
      const cat = await serialRequest();
      setCatalog(cat);
      applyPreferences(cat.preferences);
      const selected =
        id || cat.books.find((b) => b.id === localStorage.getItem('wh-book'))?.id || cat.books[0].id;
      const next = await serialRequest('/' + selected);
      localStorage.setItem('wh-book', selected);
      setBook(next);
      const list = lineage(next).filter((v) => v.kind === '章节');
      const saved = Number(localStorage.getItem('wh-chapter-' + selected));
      const start = next.meta.pilot && list.length === 2 ? list[0] : list.at(-1);
      showChapter((list.find((v) => v.id === saved) || start)?.id);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    load();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    let alive = true;
    setChapter(null);
    if (current)
      serialRequest(path + '/versions/' + current)
        .then((c) => {
          if (alive) {
            localStorage.setItem('wh-chapter-' + path.slice(1), String(current));
            setChapter(c);
          }
        })
        .catch((e) => {
          if (alive) setError(message(e));
        });
    return () => {
      alive = false;
    };
  }, [current, path, textRevision]);
  useEffect(() => {
    if (!running) return;
    let alive = true;
    let timer;
    const poll = async () => {
      try {
        const status = await serialRequest(path + '/status');
        if (!alive) return;
        if (!status.running || status.revision !== book.revision) {
          const updated = await serialRequest(path);
          if (!alive) return;
          setBook(updated);
          if (!updated.running) {
            setCurrent(
              lineage(updated)
                .filter((v) => v.kind === '章节')
                .at(-1)?.id,
            );
            setTab((view) =>
              view === 'archive' || (!updated.versions[0].number && updated.state.bible) ? 'archive' : 'text',
            );
          }
        } else {
          setBook((prev) => ({ ...prev, phase: status.phase, progress: status.progress }));
        }
        setError('');
      } catch (e) {
        if (alive) setError(message(e));
      }
      if (alive) timer = setTimeout(poll, 1500);
    };
    timer = setTimeout(poll, 750);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [running, path, book?.revision]); // eslint-disable-line react-hooks/exhaustive-deps

  const act = async (action, payload = {}) => {
    setBusy(true);
    setError('');
    try {
      const next = await serialRequest(path, { action, revision: book.revision, ...payload });
      setBook(next);
      setModal('');
      if (action === 'restore' || (action === 'feedback' && payload.text)) setTextRevision((v) => v + 1);
      if (action === 'restore' || (action === 'decide' && payload.sample))
        showChapter(
          lineage(next)
            .filter((v) => v.kind === '章节')
            .at(-1)?.id,
        );
      if (action === 'decide' && !payload.sample) setTab(next.versions[0].number ? 'text' : 'archive');
      return true;
    } catch (e) {
      if (e.response?.status === 409) {
        await load(book.id);
        setModal('');
      }
      setError(message(e));
      return false;
    } finally {
      setBusy(false);
    }
  };
  const submit = async (e) => {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(e.currentTarget));
    if (modal === '新建作品') {
      setBusy(true);
      try {
        const { id } = await serialRequest('', values);
        setModal('');
        await load(id);
      } catch (e) {
        setError(message(e));
        setBusy(false);
      }
    } else if (modal === '创作指示') {
      act('guide', values);
    } else if (modal === '切换版本') {
      act('restore', { version: restoring.id });
    } else {
      act('run', {
        model,
        count: Number(count),
        length: Number(length),
        key: values.key,
        settingsVersion: catalog.preferences.version,
      });
    }
  };
  if (!book)
    return (
      <div className="wh-loading">
        {error || '正在打开书库…'}
        {error && <button onClick={() => load()}>重试</button>}
      </div>
    );
  const opening = !book.state.bible;
  const styleProps = { book, catalog, busy, onFeedback: (data) => act('feedback', data), error };
  const runLabel = opening ? '生成开书提案' : '自动续写';
  const percent = Math.max(0, Math.min(100, Math.round(book.progress || 0)));
  const wordCount = chapter ? chapter.text.replace(/\s/g, '').length : 0;
  return (
    <div className="wh">
      <header>
        <div className="wh-bar">
          <Link to="/" className="wh-logo">
            <AutoStoriesOutlined />
            <b>
              Write<span>HERE</span>
            </b>
          </Link>
          <span className="wh-divider" />
          <strong>长篇工坊</strong>
          <div className="wh-spacer" />
          <label className="wh-library">
            <LibraryBooksOutlined />
            <select
              value={book.id}
              disabled={busy}
              aria-label="切换作品"
              onChange={(e) => load(e.target.value)}
            >
              {catalog.books.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.title}
                </option>
              ))}
            </select>
            <KeyboardArrowDown />
          </label>
          <button
            className="wh-settings-trigger"
            aria-label="工坊设置"
            title="工坊设置"
            disabled={busy}
            onClick={() => setSettingsTab(0)}
          >
            <SettingsOutlined />
            <span>设置</span>
          </button>
          <button className="wh-new" onClick={() => open('新建作品')}>
            <Add />
            新建作品
          </button>
        </div>
      </header>
      <div className="wh-wrap">
        {!modal && (error || book.error) && (
          <div className="wh-error" role="alert">
            <span>{error || book.error}</span>
            {!running && (
              <button type="button" onClick={() => open(runLabel)}>
                {opening ? '重新生成提案' : '重新续写'}
              </button>
            )}
          </div>
        )}
        <div className="wh-grid">
          <aside className="wh-side">
            <div className="wh-cover">
              {book.meta.pilot && <Wheel />}
              <small>{book.meta.genre}</small>
              <h1>{book.meta.title}</h1>
              <span>{book.meta.pilot ? '贞观二年 · 关中' : chapters.length + ' 章'}</span>
            </div>
            <nav>
              <button className={tab === 'text' ? 'active' : ''} onClick={() => setTab('text')}>
                <MenuBookOutlined />
                章节目录 <small>{chapters.length}</small>
              </button>
              <div className="wh-toc">
                {chapters.map((v) => (
                  <button
                    key={v.id}
                    className={tab === 'text' && v.id === current ? 'selected' : ''}
                    onClick={() => showChapter(v.id)}
                  >
                    <span>{String(v.number).padStart(2, '0')}</span>
                    {v.title}
                  </button>
                ))}
              </div>
              <button
                className={tab === 'archive' ? 'active' : ''}
                onClick={() => {
                  setTab('archive');
                  window.scrollTo({ top: 0 });
                }}
              >
                <Notes />
                创作档案
              </button>
              <button
                className={tab === 'style' ? 'active' : ''}
                onClick={() => {
                  setTab('style');
                  window.scrollTo({ top: 0 });
                }}
              >
                <StyleOutlined />
                文风学习
              </button>
              <button className={tab === 'history' ? 'active' : ''} onClick={() => setTab('history')}>
                <History />
                版本记录
              </button>
              <button disabled={locked} onClick={() => open('创作指示')}>
                <Tune />
                创作指示
              </button>
              {chapters.length > 0 && (
                <a download={book.meta.title + '.txt'} href={manuscriptURL(book.id)}>
                  <DownloadOutlined />
                  导出正文
                </a>
              )}
            </nav>
          </aside>
          <section className="wh-paper">
            {tab === 'archive' ? (
              <StudioArchive
                key={book.id}
                book={book}
                chapters={chapters}
                current={current}
                onRead={showChapter}
              />
            ) : tab === 'style' ? (
              <StylePanel {...styleProps} key={book.id} onSettings={() => setSettingsTab(2)} />
            ) : tab === 'history' ? (
              <div className="wh-notes">
                <h2>版本记录</h2>
                <p>选择一个存档继续写作。切换后仍可回到其他分支。</p>
                {book.versions.map((v) => (
                  <div className="wh-history" key={v.id}>
                    <div>
                      <strong>
                        {v.kind === '章节' ? '第 ' + v.number + ' 章　' : ''}
                        {v.title}
                      </strong>
                      <p>
                        版本 {v.id} · {versions.some((k) => k.id === v.id) ? '当前分支' : '其他分支'} ·{' '}
                        {new Date(v.created.replace(' ', 'T') + 'Z').toLocaleString('zh-CN')}
                      </p>
                    </div>
                    {v.id === book.head ? (
                      <strong>当前</strong>
                    ) : (
                      <button
                        disabled={locked}
                        onClick={() => {
                          setRestoring(v);
                          open('切换版本');
                        }}
                      >
                        切换
                      </button>
                    )}
                  </div>
                ))}
              </div>
            ) : chapter && position >= 0 ? (
              <>
                <div className="wh-tools">
                  <span>
                    <BookmarkBorder />第 {chapter.bible.volume} 卷　
                    {chapter.bible.arc[chapter.bible.volume - 1].split('｜')[0].slice(0, 16)}
                  </span>
                  <div className="wh-spacer" />
                  <button aria-label="缩小字号" disabled={font <= 15} onClick={() => setFont(font - 1)}>
                    A−
                  </button>
                  <button aria-label="放大字号" disabled={font >= 25} onClick={() => setFont(font + 1)}>
                    A＋
                  </button>
                </div>
                <article style={{ fontSize: font, '--wh-spacing': catalog.preferences.spacing / 10 }}>
                  <h2>
                    第{chapters[position].number}章　{chapter.title}
                  </h2>
                  <small>
                    {chapter.origin} · 正文版本 {chapter.source || current} · {wordCount.toLocaleString()} 字
                  </small>
                  <StyleReader
                    {...styleProps}
                    key={chapter.source || current}
                    current={current}
                    chapter={chapter}
                  />
                </article>
                <div className="wh-turn">
                  <button disabled={!position} onClick={() => showChapter(chapters[position - 1].id)}>
                    <ArrowBack />
                    上一章
                  </button>
                  {position < chapters.length - 1 && (
                    <button onClick={() => showChapter(chapters[position + 1].id)}>
                      下一章
                      <ArrowForward />
                    </button>
                  )}
                  {position === chapters.length - 1 && (
                    <button
                      onClick={() => document.getElementById('wh-work').scrollIntoView({ block: 'start' })}
                    >
                      创作进度
                      <ChevronRight />
                    </button>
                  )}
                </div>
              </>
            ) : (
              <div className="wh-notes">
                <h2>{current ? '正在读取…' : book.meta.title}</h2>
                <p>{book.meta.idea}</p>
                {!current && (
                  <p>
                    {opening
                      ? '生成提案后可选择叙述口吻，再开始写作。'
                      : '进入创作档案查看卷纲和人物，或开始自动续写。'}
                  </p>
                )}
              </div>
            )}
          </section>
          <aside id="wh-work">
            {book.state.decision && <Choice key={book.head} book={book} act={act} busy={locked} />}
            <section className="wh-box">
              <div className="wh-label">
                <EditOutlined />
                写作进度
              </div>
              {running ? (
                <>
                  <p role="status">{book.phase}</p>
                  <div className="wh-progress">
                    <progress value={percent} max="100" aria-label="写作进度" />
                    <span>{percent}%</span>
                  </div>
                  <button className="wh-primary" disabled={busy} onClick={() => act('stop')}>
                    <Pause />
                    暂停写作
                  </button>
                </>
              ) : book.state.finished ? (
                <p>本书已完结</p>
              ) : book.state.decision ? (
                <p>{chapters.length ? '已写至第 ' + chapters.length + ' 章。' : ''}等你决定后继续。</p>
              ) : (
                <>
                  <p>
                    {opening
                      ? '先从一句创意生成全书规划和两种试写。'
                      : '已保存 ' + chapters.length + ' 章。遇到重大分岔，系统将自动停笔。'}
                  </p>
                  <button className="wh-primary" disabled={busy} onClick={() => open(runLabel)}>
                    {runLabel}
                    <ArrowForward />
                  </button>
                </>
              )}
              {book.state.choices.length > 0 && (
                <details>
                  <summary>最近的决定</summary>
                  <p>
                    {book.state.choices.at(-1).answer} {book.state.choices.at(-1).note}
                  </p>
                </details>
              )}
            </section>
          </aside>
        </div>
      </div>
      {settingsTab !== null && (
        <StudioSettings
          initial={catalog.preferences}
          startTab={settingsTab}
          onClose={() => setSettingsTab(null)}
          onSaved={saveSettings}
        />
      )}
      <Snackbar
        open={savedNotice}
        message="工坊设置已保存"
        autoHideDuration={2400}
        onClose={() => setSavedNotice(false)}
      />
      <Dialog
        open={!!modal}
        onClose={() => !busy && setModal('')}
        maxWidth="sm"
        fullWidth
        className="wh-modal"
      >
        <DialogTitle>
          {modal}
          <button aria-label="关闭" disabled={busy} onClick={() => setModal('')}>
            <Close />
          </button>
        </DialogTitle>
        <DialogContent>
          <form onSubmit={submit}>
            {modal === '新建作品' ? (
              <>
                <label>
                  书名
                  <input required name="title" maxLength={60} placeholder="暂定书名" />
                </label>
                <label>
                  题材
                  <select name="genre">
                    {['架空历史', '仙侠玄幻', '都市情感', '悬疑推理', '科幻', '其他'].map((v) => (
                      <option key={v}>{v}</option>
                    ))}
                  </select>
                </label>
                <label>
                  故事创意
                  <textarea
                    required
                    name="idea"
                    maxLength={4000}
                    rows={5}
                    placeholder="一句话就可以，其他细节交给总编。"
                  />
                </label>
              </>
            ) : modal === '创作指示' ? (
              <>
                <p>
                  只影响下次模型写作。可填入偏好的文风、不得擅改的决定和查证过的资料，不会改写现有正文或预写样章。
                </p>
                <textarea
                  name="guide"
                  aria-label="创作指示"
                  rows={7}
                  maxLength={4000}
                  defaultValue={book.state.guide}
                />
              </>
            ) : modal === '切换版本' ? (
              <p>
                切换到版本 {restoring?.id}「{restoring?.title}」并同步恢复当时的记忆和决策。当前版本会保留。
              </p>
            ) : (
              <>
                <p>
                  本次将把创作资料发给所选模型服务（默认 {catalog.provider}）。
                  {opening
                    ? '生成提案后停笔，等待你定调。'
                    : '每章涉及多次模型调用，按服务方计费，遇到重要选择会提前暂停。'}
                  {catalog.preferences.autoStyle &&
                    '已开启文风学习，相关反馈和样例将随写作发送，分析、审稿与复盘会增加模型调用。'}
                </p>
                <label>
                  本批默认模型
                  <input required maxLength={200} value={model} onChange={(e) => setModel(e.target.value)} />
                </label>
                {Object.keys(catalog.preferences.roles).length > 0 && (
                  <p>
                    以下角色已单独指定模型：
                    {Object.entries(catalog.preferences.roles)
                      .map(([name, id]) => {
                        const route = modelRoute(catalog.preferences, name);
                        return name + ' · ' + route.service + ' / ' + id;
                      })
                      .join('，')}
                  </p>
                )}
                <label>
                  API Key
                  <input
                    type="password"
                    autoComplete="off"
                    required={!catalog.configured}
                    name="key"
                    placeholder={catalog.configured ? '留空使用工坊设置' : '仅本批使用，可在工坊设置中保存'}
                  />
                </label>
                {!opening && (
                  <>
                    <label>
                      本批最多写几章
                      <input
                        type="number"
                        min="1"
                        max="10"
                        required
                        value={count}
                        onChange={(e) => setCount(e.target.value)}
                      />
                    </label>
                    <label>
                      每章目标字数
                      <input
                        type="number"
                        min="800"
                        max="6000"
                        required
                        value={length}
                        onChange={(e) => setLength(e.target.value)}
                      />
                    </label>
                  </>
                )}
              </>
            )}
            {error && (
              <div className="wh-error" role="alert">
                {error}
              </div>
            )}
            <button className="wh-primary" disabled={busy}>
              <Check />
              {busy ? '正在提交…' : modal === runLabel ? '开始生成' : '确认'}
            </button>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
export default Studio;
