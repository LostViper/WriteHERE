import React, { useEffect, useState } from 'react';
import {
  AutoStoriesOutlined,
  AccountTreeOutlined,
  PersonOutline,
  PublicOutlined,
  HistoryOutlined,
  LayersOutlined,
  FactCheckOutlined,
  TimelineOutlined,
  Search,
  ArrowForward,
  Close,
  ExpandMore,
  KeyboardArrowRight,
} from '@mui/icons-material';
import { serialRequest } from '../utils/api';
import './StudioArchive.css';

const sections = [
  ['档案动态', TimelineOutlined],
  ['故事起点', AutoStoriesOutlined],
  ['全书规划', AccountTreeOutlined],
  ['人物关系', PersonOutline],
  ['世界设定', PublicOutlined],
  ['资源伏笔', LayersOutlined],
  ['事件年表', HistoryOutlined],
  ['工作记录', FactCheckOutlined],
];
const isPerson = (r) => ['人物', '关系'].includes(r.kind);
const nameOf = (r) => (r.other ? r.name + ' · ' + r.other : r.name);
const volume = (title, i) => '第 ' + (i + 1) + ' 卷　' + title.split('｜')[0].slice(0, 24);
const where = (p) => '第 ' + p.number + ' 章';
const atPage = (r, p) => ({ ...r, page: p });

function Empty({ children }) {
  return <p className="ar-empty">{children}</p>;
}

function Tags({ values, selected, select, label }) {
  return (
    <div role="group" aria-label={label} className="ar-tags">
      {values.map((v) => (
        <button key={v} aria-pressed={selected === v} onClick={() => select(v)}>
          {v}
        </button>
      ))}
    </div>
  );
}

function Read({ p, onRead }) {
  return (
    <button className="ar-read" onClick={() => onRead(p.id)}>
      {where(p)} · {p.title}
      <ArrowForward />
    </button>
  );
}

function Evidence({ entry: r, onRead }) {
  if (!r.page) return <span className="ar-muted">开书初设</span>;
  return (
    <details className="ar-proof">
      <summary>
        <KeyboardArrowRight />第 {r.page.number} 章 · 查看依据{r.page.edited ? '（修文前）' : ''}
      </summary>
      <blockquote>{r.quote}</blockquote>
      <Read p={r.page} onRead={onRead} />
    </details>
  );
}

function RecordGroup({ records, onRead }) {
  const [latest, ...past] = records;
  return (
    <section className="ar-record">
      <div className="ar-between">
        <h4>{nameOf(latest)}</h4>
        <small>{latest.kind}</small>
      </div>
      <p>{latest.detail}</p>
      <Evidence entry={latest} onRead={onRead} />
      {past.length > 0 && (
        <details className="ar-past">
          <summary>
            <ExpandMore />
            沿革 · {past.length} 条早期记录
          </summary>
          {past.map((r, i) => (
            <div key={i}>
              <p>{r.detail}</p>
              <Evidence entry={r} onRead={onRead} />
            </div>
          ))}
        </details>
      )}
    </section>
  );
}

function grouped(records) {
  const groups = new Map();
  records.forEach((r) => {
    const key = JSON.stringify([r.kind, ...[r.name, r.other].filter(Boolean).sort()]);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(r);
  });
  return Array.from(groups.values());
}

function GroupList({ records, onRead, query = '' }) {
  const groups = grouped(records).filter((rows) =>
    rows.some((r) => [r.name, r.detail, r.quote, r.kind].some((s) => s?.includes(query.trim()))),
  );
  if (!groups.length && query.trim()) return <Empty>这个分类下没有匹配的设定。</Empty>;
  return groups.map((rows) => (
    <RecordGroup key={rows[0].kind + nameOf(rows[0])} records={rows} onRead={onRead} />
  ));
}

function Dashboard({ data, b, latest, go, onRead, world, people }) {
  if (!b)
    return (
      <>
        <h3>等待开书提案</h3>
        <Empty>生成提案后会建立卷纲、初始人物和世界设定。每章通过审校后，档案会随正文一起更新。</Empty>
        <button className="ar-read" onClick={() => go('故事起点')}>
          查看已有创意 <ArrowForward />
        </button>
      </>
    );
  const stats = [
    ['全书规划', b.arc.length, '卷'],
    ['人物关系', people.length, '人'],
    ['世界设定', grouped(world).length, '项'],
    ['资源伏笔', b.threads.length, '条线索'],
  ];
  return (
    <>
      <div className="ar-stats">
        {stats.map(([key, n, unit]) => (
          <button key={key} onClick={() => go(key)}>
            <span>
              <b>{n}</b> {unit}
            </span>
            {key === '资源伏笔' ? '未解伏笔' : key}
          </button>
        ))}
      </div>
      {latest ? (
        <>
          <div className="ar-headline">
            <small>{volume(b.arc[latest.volume - 1], latest.volume - 1)}</small>
            <Read p={latest} onRead={onRead} />
            <p>{latest.event}</p>
          </div>
          <h3>本章变化</h3>
          <div className="ar-updates">
            {[
              ['人物关系', '人物入档', latest.introduced],
              [
                '人物关系',
                '处境变化',
                latest.records.filter((r) => r.kind === '人物').map((r) => r.name + '　' + r.detail),
              ],
              [
                '人物关系',
                '人物获知',
                Object.entries(latest.known).map(([name, facts]) => name + '　' + facts.join(' ')),
              ],
              [
                '世界设定',
                '设定变动',
                latest.records.filter((r) => !isPerson(r)).map((r) => r.name + '　' + r.detail),
              ],
              [
                '人物关系',
                '关系变化',
                latest.records.filter((r) => r.kind === '关系').map((r) => nameOf(r) + '　' + r.detail),
              ],
              ['资源伏笔', '资源新增', latest.resources.added],
              ['资源伏笔', '新列伏笔', latest.threads.added],
              [
                '资源伏笔',
                '伏笔进展',
                (latest.threadChanges || [])
                  .filter((event) => event.action !== 'plant')
                  .map((event) => threadStatus[event.action] + ' · ' + event.name + '　' + event.detail),
              ],
              ['资源伏笔', '资源移出', latest.resources.removed],
              ['资源伏笔', '旧稿移出', latest.threadChanges ? [] : latest.threads.removed],
            ].map(
              ([key, label, lines]) =>
                lines.length > 0 && (
                  <div className="ar-update" key={label}>
                    <button onClick={() => go(key, label.startsWith('资源'))}>
                      {label}
                      <KeyboardArrowRight />
                    </button>
                    <div>
                      {lines.map((s, i) => (
                        <p key={i}>{s}</p>
                      ))}
                    </div>
                  </div>
                ),
            )}
          </div>
        </>
      ) : (
        <Empty>开书档案已建立。章节通过审校后，这里会显示本章变化。</Empty>
      )}
      {data.decision && (
        <>
          <h3>待作者决定</h3>
          <p>{data.decision.question}</p>
        </>
      )}
    </>
  );
}

function Origin({ data, book, b }) {
  return (
    <>
      <h3>故事起点</h3>
      <p className="ar-lead">{book.meta.idea}</p>
      {b && (
        <>
          <h3>叙述约定</h3>
          <p>{b.voice}</p>
          <h3>保留给作者的决定</h3>
          <p>{b.reserved}</p>
        </>
      )}
      {data.guide && (
        <>
          <h3>作者指示</h3>
          <p>{data.guide}</p>
        </>
      )}
      {book.meta.sources.length > 0 && (
        <>
          <h3>资料来源</h3>
          {book.meta.sources.map((s) => (
            <div key={s.url} className="ar-record">
              <a href={s.url} target="_blank" rel="noreferrer">
                {s.title} ↗
              </a>
              <p>{s.note}</p>
            </div>
          ))}
        </>
      )}
    </>
  );
}

function Outline({ b, data, onRead }) {
  return (
    <>
      <h3>全书规划</h3>
      <p className="ar-muted">卷纲保留原定方向。卷下的章节记录实际进展。</p>
      {b.arc.map((title, i) => {
        const parts = title.split('｜');
        const card = (b.volumes && b.volumes[i]) || null;
        const pages = data.pages.filter((p) => p.volume === i + 1);
        const proofs = pages.filter((p) => p.volumeEnd);
        const proof = proofs.filter((p) => p.volumeEnd.valid !== false).at(-1) || proofs.at(-1);
        return (
          <section className={'ar-volume' + (b.volume === i + 1 ? ' ar-current' : '')} key={i}>
            <div className="ar-between">
              <h4>
                第 {i + 1} 卷　{card ? card.name : parts.length > 1 ? parts[0] : ''}
              </h4>
              <small>{b.volume === i + 1 ? '当前卷' : pages.length ? '已有正文' : '规划中'}</small>
            </div>
            {card ? (
              <div className="ar-card">
                <p>
                  <strong>开局</strong>
                  {card.pressure}
                </p>
                <p>
                  <strong>冲突</strong>
                  {card.conflict}
                </p>
                <p>
                  <strong>目标</strong>
                  {card.goal}
                </p>
                <p>
                  <strong>卷末验收</strong>
                  {card.finish || card.goal || card.name}
                </p>
                <p className="ar-muted">
                  预算 {card.budget[0]}–{card.budget[1]} 章 · 已写 {pages.length} 章
                </p>
                {proof ? (
                  <div className="ar-sub">
                    <strong>{proof.volumeEnd.valid === false ? '修文后待复核' : '已验收'}</strong>
                    <p>{proof.volumeEnd.detail}</p>
                    <Evidence entry={{ ...proof.volumeEnd, page: proof }} onRead={onRead} />
                  </div>
                ) : (
                  b.volume === i + 1 && <small>待正文证实卷末目标后方可换卷。</small>
                )}
              </div>
            ) : (
              <p>{parts.length > 1 ? parts.slice(1).join('｜') : title}</p>
            )}
            {pages.length > 0 && (
              <details>
                <summary>
                  <ExpandMore />
                  已写 {pages.length} 章 · 展开进展
                </summary>
                {pages.map((p) => (
                  <div className="ar-sub" key={p.id}>
                    <Read p={p} onRead={onRead} />
                    <p>{p.event}</p>
                  </div>
                ))}
              </details>
            )}
          </section>
        );
      })}
      {!!b.summary && (
        <>
          <h3>至今回顾</h3>
          <p>{b.summary}</p>
        </>
      )}
    </>
  );
}

function Cast({ data, b, records, people, onRead }) {
  const [focus, setFocus] = useState('');
  const [query, setQuery] = useState('');
  const visible = people.filter((n) => n.includes(query.trim()) || b.cast[n].includes(query.trim()));
  const name = visible.includes(focus) ? focus : visible[0];
  const profile = records.filter((r) => r.kind === '人物' && r.name === name);
  const relations = records.filter((r) => r.kind === '关系' && (r.name === name || r.other === name));
  const facts = data.pages.filter((p) => p.known[name]).reverse();
  return (
    <>
      <h3>人物关系 · {people.length} 人</h3>
      {(people.length > 10 || query) && (
        <div className="ar-input">
          <Search />
          <input
            aria-label="查找人物"
            placeholder="输入姓名或人物简介关键词"
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
      )}
      {!name ? (
        <Empty>没有匹配的人物。</Empty>
      ) : (
        <React.Fragment key={name}>
          <Tags values={visible} selected={name} select={setFocus} label="选择人物" />
          <section className="ar-profile">
            <div className="ar-between">
              <h4>{name}</h4>
              <small>人物底稿</small>
            </div>
            <p>{b.cast[name]}</p>
            {profile.length > 0 && (
              <div className="ar-sub">
                <small>最近处境</small>
                <p>{profile[0].detail}</p>
                <Evidence entry={profile[0]} onRead={onRead} />
                {profile.length > 1 && (
                  <details>
                    <summary>
                      <ExpandMore />
                      过往处境 · {profile.length - 1}
                    </summary>
                    {profile.slice(1).map((r, i) => (
                      <div key={i}>
                        <p>{r.detail}</p>
                        <Evidence entry={r} onRead={onRead} />
                      </div>
                    ))}
                  </details>
                )}
              </div>
            )}
          </section>
          <h3>与他人的关系</h3>
          {relations.length ? (
            <GroupList records={relations} onRead={onRead} />
          ) : (
            <Empty>尚未记录与其他人物的关系。</Empty>
          )}
          <h3>本人所知</h3>
          <p className="ar-muted">人物推演只使用自身档案和当时已知的消息。</p>
          {facts.length ? (
            facts.map((p) => (
              <div key={p.id} className="ar-marker">
                <Read p={p} onRead={onRead} />
                {p.known[name].map((s, i) => (
                  <p key={i}>{s}</p>
                ))}
              </div>
            ))
          ) : (
            <Empty>尚无新消息。</Empty>
          )}
        </React.Fragment>
      )}
    </>
  );
}

function World({ b, world, onRead }) {
  const [kind, setKind] = useState('全部');
  const [query, setQuery] = useState('');
  const tags = ['全部', ...new Set(world.map((r) => r.kind))];
  const selected = tags.includes(kind) ? kind : '全部';
  return (
    <>
      <h3>世界设定</h3>
      <details className="ar-rules" open={!world.length}>
        <summary>
          <ExpandMore />
          世界底稿与边界
        </summary>
        <p>{b.rules}</p>
      </details>
      {!!world.length && <Tags values={tags} selected={selected} select={setKind} label="设定分类" />}
      {!!world.length && (
        <div className="ar-input">
          <Search />
          <input
            aria-label="查找设定"
            placeholder="查找设定、沿革或原文"
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
      )}
      <GroupList
        records={world.filter((r) => selected === '全部' || r.kind === selected)}
        query={query}
        onRead={onRead}
      />
      {!world.length && <Empty>尚无分项设定。后续章节中有原文依据的新设定会归到这里。</Empty>}
    </>
  );
}

const threadStatus = {
  plant: '已埋设',
  advance: '有进展',
  resolve: '已回收',
  abandon: '已废弃',
  archived: '旧稿移出',
};

function ThreadHistory({ data, kind, onRead }) {
  const pages = new Map(data.pages.map((p) => [p.id, p]));
  const records =
    data.threadRecords ?? data.bible.threads.map((name) => ({ name, status: 'plant', history: [] }));
  const rows = records
    .filter(({ status }) =>
      kind === '未解伏笔' ? status === 'plant' || status === 'advance' : threadStatus[status] === kind,
    )
    .sort((a, b) => (b.history.at(-1)?.chapter || 0) - (a.history.at(-1)?.chapter || 0));
  if (!rows.length) return <Empty>暂无这类伏笔。</Empty>;
  return (
    <>
      {kind === '旧稿移出' && (
        <p className="ar-muted">旧清单曾移除这些条目，未记录具体原因，暂不计为已回收。</p>
      )}
      {rows.map((row) => {
        const events = row.history.slice().reverse();
        const latest = events[0];
        return (
          <section className="ar-record" key={row.name}>
            <div className="ar-between">
              <h4>{row.name}</h4>
              <small>{threadStatus[row.status]}</small>
            </div>
            {latest?.detail && <p>{latest.detail}</p>}
            {latest ? (
              <details>
                <summary>
                  <ExpandMore />第 {latest.chapter} 章更新 · {events.length} 条记录
                </summary>
                {events.map((event) => {
                  const page = pages.get(event.version);
                  return (
                    <div key={event.version} className="ar-sub">
                      <strong>{threadStatus[event.action]}</strong>
                      {event !== latest && event.detail && <p>{event.detail}</p>}
                      {event.quote ? (
                        <Evidence entry={{ ...event, page }} onRead={onRead} />
                      ) : (
                        <Read p={page} onRead={onRead} />
                      )}
                    </div>
                  );
                })}
              </details>
            ) : (
              <span className="ar-muted">开书初设</span>
            )}
          </section>
        );
      })}
    </>
  );
}

function Ledger({ b, data, onRead, stock }) {
  const [kind, setKind] = useState(stock ? '在用资源' : '未解伏笔');
  const changed = data.pages.filter((p) => p.resources.added.length || p.resources.removed.length).reverse();
  const kinds = ['未解伏笔'];
  if (data.threadRecords) kinds.push('已回收', '已废弃');
  if (data.threadRecords?.some((r) => r.status === 'archived')) kinds.push('旧稿移出');
  kinds.push('在用资源');
  return (
    <>
      <h3>资源伏笔</h3>
      <Tags values={kinds} selected={kind} select={setKind} label="清单选择" />
      {kind !== '在用资源' ? (
        <ThreadHistory data={data} kind={kind} onRead={onRead} />
      ) : (
        <>
          {b.resources.length ? (
            b.resources.map((s) => {
              const from = changed.find((p) => p.resources.added.includes(s));
              return (
                <div key={s} className="ar-row">
                  <p>{s}</p>
                  <small>{from ? where(from) + ' 列入' : '开书初设'}</small>
                </div>
              );
            })
          ) : (
            <Empty>当前没有条目。</Empty>
          )}
          <h3>资源变动</h3>
          {changed.map((p) => (
            <div className="ar-marker" key={p.id}>
              <Read p={p} onRead={onRead} />
              {p.resources.added.map((s, i) => (
                <p key={i}>
                  <b>列入　</b>
                  {s}
                </p>
              ))}
              {p.resources.removed.map((s, i) => (
                <p key={i} className="ar-muted">
                  移出　{s}
                </p>
              ))}
            </div>
          ))}
        </>
      )}
    </>
  );
}

function Timeline({ data, onRead, preview }) {
  const [query, setQuery] = useState('');
  const pages = data.pages
    .filter((p) =>
      [p.event, p.title, String(p.number), ...Object.keys(p.known)].some((s) => s.includes(query.trim())),
    )
    .reverse();
  return (
    <>
      <h3>事件年表</h3>
      {data.choices.length > 0 && (
        <details className="ar-rules">
          <summary>
            <ExpandMore />
            作者决定 · {data.choices.length} 次
          </summary>
          {data.choices.map((c, i) => (
            <div key={i} className="ar-sub">
              <small>{c.after ? '第 ' + c.after + ' 章后' : '开篇前'}</small>
              <h4>{c.question}</h4>
              <p>
                {c.answer}　{c.note}
              </p>
              {c.detail && <p className="ar-muted">{c.detail}</p>}
            </div>
          ))}
        </details>
      )}
      <div className="ar-input">
        <Search />
        <input
          value={query}
          type="search"
          aria-label="查找事件"
          placeholder="查找章节、人物或事件"
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>
      {pages.map((p) => (
        <div key={p.id} className="ar-marker">
          <Read p={p} onRead={onRead} />
          <p>{p.event}</p>
          <button className="ar-read" onClick={() => preview(p.id)}>
            回看当章档案 <ArrowForward />
          </button>
        </div>
      ))}
      {!pages.length && <Empty>{query ? '没有符合的事件。' : '暂无已写章节。'}</Empty>}
    </>
  );
}

function Work({ data, latest, onRead }) {
  return (
    <>
      <h3>工作记录</h3>
      {latest && <Read p={latest} onRead={onRead} />}
      <p className="ar-muted">
        通过上方章节选择器切换审稿记录。{latest?.edited ? '当前章修过文，以下为原稿记录。' : ''}
      </p>
      {Object.keys(data.trace).length ? (
        Object.entries(data.trace).map(([k, v]) => (
          <details className="ar-rules" key={k}>
            <summary>
              <ExpandMore />
              {k}
            </summary>
            {v && typeof v === 'object' ? (
              Object.entries(v).map(([n, t]) => (
                <p key={n}>
                  {n}　{String(t)}
                </p>
              ))
            ) : (
              <p>{String(v)}</p>
            )}
          </details>
        ))
      ) : (
        <Empty>{latest ? '预写样章没有模型审稿记录。' : '章节生成后可在此查阅。'}</Empty>
      )}
    </>
  );
}

function Panel({ data, book, onRead, go, preview, section, stock }) {
  const b = data.bible;
  const records = data.pages
    .slice()
    .reverse()
    .flatMap((p) => p.records.map((r) => atPage(r, p)))
    .concat(data.base);
  const props = {
    b,
    book,
    data,
    go,
    preview,
    stock,
    records,
    onRead,
    latest: data.pages.at(-1),
    world: records.filter((r) => !isPerson(r)),
    people: Object.keys(b?.cast || {}),
  };
  if (!b && !['故事起点', '档案动态'].includes(section))
    return <Empty>完成开书提案后，这里将显示{section}。</Empty>;
  const View = {
    档案动态: Dashboard,
    故事起点: Origin,
    全书规划: Outline,
    人物关系: Cast,
    世界设定: World,
    资源伏笔: Ledger,
    事件年表: Timeline,
    工作记录: Work,
  }[section];
  return <View {...props} />;
}

export default function StudioArchive({ book, chapters, current, onRead }) {
  const [section, setSection] = useState('档案动态');
  const [stock, setStock] = useState(false);
  const [at, setAt] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [retry, refresh] = useState(0);
  const snapshot = chapters.some((p) => p.id === at) ? at : '';
  useEffect(() => {
    let live = true;
    setError('');
    serialRequest('/' + book.id + '/archive' + (snapshot ? '?at=' + snapshot : ''))
      .then((next) => {
        if (live) setData({ ...next, at: snapshot });
      })
      .catch((e) => {
        if (live) setError(e.response?.data?.error || '读取档案失败，请重试。');
      });
    return () => {
      live = false;
    };
  }, [book.id, book.head, snapshot, retry]);
  function go(key, resources = false) {
    setStock(resources);
    setSection(key);
    if (key === '工作记录' && !at && current && current !== chapters.at(-1)?.id) setAt(current);
    window.scrollTo({ top: 0 });
  }
  function preview(id) {
    setAt(id);
    go('档案动态');
  }
  const latest = chapters.at(-1);
  return (
    <div className="wh-archive">
      <div className="ar-top">
        <div className="ar-between">
          <h2>创作档案</h2>
          {latest && (
            <select
              aria-label="按章回看档案"
              value={snapshot}
              onChange={(e) => setAt(Number(e.target.value) || '')}
            >
              <option value="">最新 · 已同步至第 {latest.number} 章</option>
              {chapters
                .slice()
                .reverse()
                .map((p) => (
                  <option value={p.id} key={p.id}>
                    回看第 {p.number} 章 · {p.title}
                  </option>
                ))}
            </select>
          )}
        </div>
        <div className="ar-tabs" role="group" aria-label="档案分类">
          {sections.map(([label, Icon]) => (
            <button aria-pressed={label === section} key={label} onClick={() => go(label)}>
              <Icon />
              {label}
            </button>
          ))}
        </div>
      </div>
      <div className="ar-content">
        {snapshot !== '' && (
          <div className="ar-reading">
            回看当时的档案，不改变续写位置。
            <button onClick={() => setAt('')}>
              <Close />
              返回最新
            </button>
          </div>
        )}
        {error ? (
          <div className="wh-error" role="alert">
            {error}
            <button onClick={() => refresh((t) => t + 1)}>重试</button>
          </div>
        ) : data && data.at === snapshot ? (
          <Panel {...{ data, book, onRead, section, go, preview, stock }} />
        ) : (
          <Empty>正在整理档案…</Empty>
        )}
      </div>
    </div>
  );
}
