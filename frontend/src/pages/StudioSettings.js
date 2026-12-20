import React, { useState } from 'react';
import { Dialog, DialogContent, DialogTitle, DialogActions } from '@mui/material';
import {
  Close,
  Check,
  Tune,
  GroupsOutlined,
  DnsOutlined,
  Refresh,
  MenuBookOutlined,
} from '@mui/icons-material';
import { serialRequest } from '../utils/api';
import './StudioSettings.css';

const sections = [
  ['模型服务', DnsOutlined],
  ['角色分工', GroupsOutlined],
  ['写作默认值', Tune],
  ['阅读', MenuBookOutlined],
];
const keyLabels = {
  keychain: '已存入本机钥匙串',
  session: '仅本次服务有效',
  environment: '使用环境变量',
  none: '尚未配置密钥',
};
const endpoint = (value) =>
  value
    .trim()
    .replace(/\/+$/, '')
    .replace(/\/chat\/completions$/, '');
const editable = (prefs, defaults = false) => {
  const values = defaults ? prefs.defaults : prefs;
  return Object.fromEntries(Object.keys(prefs.defaults).map((k) => [k, values[k]]));
};

export default function StudioSettings({ initial, startTab, onClose, onSaved }) {
  const [draft, setDraft] = useState(() => editable(initial));
  const [tab, setTab] = useState(startTab);
  const [key, setKey] = useState('');
  const [storage, setStorage] = useState(initial.keychain ? 'keychain' : 'session');
  const [clear, setClear] = useState(false);
  const [models, setModels] = useState([]);
  const [loading, setLoading] = useState('');
  const [notice, setNotice] = useState(null);
  const changed = endpoint(draft.endpoint) !== initial.endpoint;
  const hasSaved = ['keychain', 'session'].includes(initial.source);
  const modelOptions = (
    <datalist id="wh-model-options">
      {models.map((item) => (
        <option key={item} value={item} />
      ))}
    </datalist>
  );
  function set(name, value) {
    setDraft((prev) => ({ ...prev, [name]: value }));
    setNotice(null);
    if (name === 'endpoint') {
      setModels([]);
      setKey('');
      setClear(false);
    }
  }
  function reset() {
    setDraft(editable(initial, true));
    setKey('');
    setClear(false);
    setModels([]);
    setTab(0);
    setNotice({ text: '已填入默认值，点击保存后生效。' });
  }
  function number(name, label, min, max, step = 1) {
    return (
      <label>
        {label}
        <input
          aria-label={label}
          type="number"
          min={min}
          max={max}
          step={step}
          value={draft[name] ?? ''}
          placeholder={name === 'temperature' ? '沿用模型默认值' : ''}
          onChange={(e) => set(name, e.target.value === '' ? null : Number(e.target.value))}
        />
      </label>
    );
  }
  async function submit(action) {
    setNotice(null);
    setLoading(action);
    try {
      const data = { ...draft, version: initial.version, key, storage, clearKey: clear };
      if (action === 'models' && !data.model.trim()) data.model = initial.model;
      const result = await serialRequest('/settings' + (action === 'save' ? '' : '/' + action), data);
      if (action === 'save') {
        onSaved(result);
        return;
      }
      if (action === 'models') {
        setModels(result.models);
        setNotice({ text: '已获取 ' + result.models.length + ' 个模型，可在模型名输入框中选择。' });
      } else setNotice({ text: '默认模型已成功返回文本。' });
    } catch (e) {
      setNotice({ error: true, text: e.response?.data?.error || '请求失败，请检查本机服务或网络连接。' });
    } finally {
      setLoading('');
    }
  }
  return (
    <Dialog
      open
      onClose={() => !loading && onClose()}
      fullWidth
      maxWidth="sm"
      className="wh-modal wh-settings"
      aria-labelledby="wh-settings-heading"
    >
      <DialogTitle id="wh-settings-heading">
        工坊设置
        <button aria-label="关闭设置" disabled={!!loading} onClick={onClose}>
          <Close />
        </button>
      </DialogTitle>
      <div className="wh-set-tabs">
        {sections.map(([name, Icon], i) => (
          <button
            key={name}
            disabled={!!loading}
            aria-pressed={tab === i}
            onClick={() => {
              setTab(i);
              setNotice(null);
            }}
          >
            <Icon />
            {name}
          </button>
        ))}
      </div>
      <DialogContent key={tab}>
        <fieldset disabled={!!loading}>
          {modelOptions}
          {tab === 0 && (
            <>
              <label>
                接口地址（Base URL）
                <input
                  type="url"
                  value={draft.endpoint}
                  maxLength={500}
                  onChange={(e) => set('endpoint', e.target.value)}
                  placeholder="https://api.openai.com/v1"
                />
              </label>
              <p>使用 OpenAI 兼容接口，自动追加 /chat/completions。本机服务也可使用 HTTP。</p>
              <label>
                API Key
                <input
                  type="password"
                  autoComplete="new-password"
                  value={key}
                  maxLength={2048}
                  placeholder={
                    changed
                      ? '新地址需要重新填写密钥'
                      : clear
                        ? '保存后移除原密钥'
                        : hasSaved
                          ? '留空保留原密钥，输入新值替换'
                          : '本机免密服务可留空'
                  }
                  onChange={(e) => {
                    setKey(e.target.value);
                    setClear(false);
                    setModels([]);
                    setNotice(null);
                  }}
                />
              </label>
              {key ? (
                <label>
                  密钥保存方式
                  <select value={storage} onChange={(e) => setStorage(e.target.value)}>
                    {initial.keychain && <option value="keychain">macOS 钥匙串 · 重启后仍可用</option>}
                    <option value="session">仅本次服务 · 后端退出后清除</option>
                  </select>
                </label>
              ) : (
                <div className="wh-key-row">
                  <span>
                    {changed
                      ? hasSaved
                        ? '保存新地址会清除旧地址的密钥。'
                        : '不会沿用旧地址的密钥。'
                      : clear
                        ? '保存时将移除本机密钥'
                        : keyLabels[initial.source]}
                  </span>
                  {hasSaved && !changed && (
                    <button
                      onClick={() => {
                        setClear(!clear);
                        setNotice(null);
                        setModels([]);
                      }}
                    >
                      {clear ? '撤销移除' : '移除密钥'}
                    </button>
                  )}
                </div>
              )}
              <div className="wh-model-row">
                <label>
                  默认模型
                  <input
                    list="wh-model-options"
                    value={draft.model}
                    maxLength={200}
                    autoComplete="off"
                    onChange={(e) => set('model', e.target.value)}
                    placeholder="填写服务商提供的模型 ID"
                  />
                </label>
                <button className="wh-outline" onClick={() => submit('models')}>
                  {loading === 'models' ? '获取中…' : '获取模型'}
                </button>
              </div>
              <div className="wh-set-pair">
                {number('timeout', '单次请求超时（秒）', 10, 600)}
                {number('temperature', '采样温度（可选）', 0, 2, 0.1)}
              </div>
              <div className="wh-model-row wh-test-row">
                <button className="wh-outline" onClick={() => submit('test')}>
                  {loading === 'test' ? '连接中…' : '测试连接'}
                </button>
                <span>发送一条简短测试，可能产生少量费用。不会发送书稿。</span>
              </div>
            </>
          )}
          {tab === 1 && (
            <>
              <p>可为各个角色选择同一接口下的不同模型。留空跟随本批默认模型，主笔同时负责修订和重写。</p>
              <div className="wh-set-pair">
                {initial.roleNames.map((role) => (
                  <label key={role}>
                    {role}
                    <input
                      list="wh-model-options"
                      value={draft.roles[role] || ''}
                      maxLength={200}
                      onChange={(e) => set('roles', { ...draft.roles, [role]: e.target.value })}
                      placeholder={'默认 · ' + draft.model}
                    />
                  </label>
                ))}
              </div>
              <button className="wh-outline" onClick={() => set('roles', {})}>
                全部跟随默认模型
              </button>
            </>
          )}
          {tab === 2 && (
            <>
              <p>适用于所有作品。每次开始续写前可以临时调整篇幅和章数。</p>
              <div className="wh-set-pair">
                {number('count', '每批章数（1–10）', 1, 10)}
                {number('length', '每章目标字数（800–6000）', 800, 6000)}
              </div>
              {number('revisions', '最多自动修订轮数（0–3）', 0, 3)}
              <p>设为 0 仍会审校。出现硬伤时停止写作，保留上一次通过审校的版本。</p>
              <label>
                文风学习与自我迭代
                <select
                  value={draft.autoStyle ? 'on' : 'off'}
                  onChange={(e) => set('autoStyle', e.target.value === 'on')}
                >
                  <option value="on">开启 · 自动学习、审稿与复盘</option>
                  <option value="off">关闭 · 仅本地记录反馈</option>
                </select>
              </label>
              <p>
                开启时，写作会将相关反馈和样例发给模型，每章增加文风审稿，每五章复盘。额外调用按服务方计费。
              </p>
              <label>
                通用写作要求
                <textarea
                  rows={5}
                  value={draft.guide}
                  maxLength={2000}
                  onChange={(e) => set('guide', e.target.value)}
                  placeholder="例如：少用解释性旁白，让人物用行动表达立场。"
                />
              </label>
              <p>与单本作品的创作指示冲突时，优先采用该书指示。</p>
            </>
          )}
          {tab === 3 && (
            <>
              <label>
                正文字号　{draft.font} px
                <input
                  type="range"
                  min="15"
                  max="25"
                  value={draft.font}
                  onChange={(e) => set('font', Number(e.target.value))}
                />
              </label>
              <label>
                行距　{(draft.spacing / 10).toFixed(1)} 倍
                <input
                  type="range"
                  min="15"
                  max="25"
                  value={draft.spacing}
                  onChange={(e) => set('spacing', Number(e.target.value))}
                />
              </label>
              <div className="wh-sample" style={{ fontSize: draft.font, lineHeight: draft.spacing / 10 }}>
                石莺来拆磨的时候，沈砚正在磨里找一颗牙。
                <br />
                她带了两把锄，一把自己扛，一把递给他。
              </div>
              <p>保存后应用到所有作品。阅读页的 A− 和 A＋ 可临时调整字号。</p>
            </>
          )}
        </fieldset>
      </DialogContent>
      {notice && (
        <div
          role={notice.error ? 'alert' : 'status'}
          className={'wh-set-feedback' + (notice.error ? ' error' : '')}
        >
          {notice.text}
        </div>
      )}
      <DialogActions>
        <button disabled={!!loading} onClick={reset}>
          <Refresh />
          恢复默认
        </button>
        <div className="wh-spacer" />
        <button disabled={!!loading} onClick={onClose}>
          取消
        </button>
        <button disabled={!!loading} className="wh-primary" onClick={() => submit('save')}>
          <Check />
          保存设置
        </button>
      </DialogActions>
    </Dialog>
  );
}
