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
import { RoleEditor, ServiceEditor } from './StudioModels';
import './StudioSettings.css';

const sections = [
  ['模型服务', DnsOutlined],
  ['角色分工', GroupsOutlined],
  ['写作默认值', Tune],
  ['阅读', MenuBookOutlined],
];
const editable = (prefs, defaults = false) => {
  const values = defaults ? prefs.defaults : prefs;
  return Object.fromEntries(Object.keys(prefs.defaults).map((k) => [k, values[k]]));
};

export default function StudioSettings({ initial, startTab, onClose, onSaved }) {
  const blankCredentials = () => ({
    key: '',
    storage: initial.keychain ? 'keychain' : initial.file ? 'file' : 'session',
    clearKey: false,
  });
  const [draft, setDraft] = useState(() => ({ ...editable(initial), ...blankCredentials() }));
  const [tab, setTab] = useState(startTab);
  const [active, setActive] = useState('');
  const [models, setModels] = useState({});
  const [loading, setLoading] = useState('');
  const [notice, setNotice] = useState(null);
  const modelOptions = Object.entries(models).map(([pid, names]) => (
    <datalist id={'wh-models-' + pid} key={pid || 'default'}>
      {names.map((item) => (
        <option key={item} value={item} />
      ))}
    </datalist>
  ));
  const assignedModels = Object.entries(draft.roles)
    .filter(([role]) => (draft.roleProviders[role] || draft.defaultProvider || '') === active)
    .map(([, name]) => name);
  const currentModel = active ? draft.providers[active]?.model : draft.model;
  const modelChoices = [...new Set([...(models[active] || []), currentModel, ...assignedModels].filter(Boolean))];
  function set(name, value) {
    setDraft((prev) => ({ ...prev, [name]: value }));
    setNotice(null);
  }
  function updateRoot(patch) {
    const next = 'endpoint' in patch ? { ...patch, key: '', clearKey: false } : patch;
    setDraft((prev) => ({ ...prev, ...next }));
    if ('endpoint' in patch) setModels((prev) => ({ ...prev, '': [] }));
    setNotice(null);
  }
  function updateProvider(patch) {
    const next = 'endpoint' in patch ? { ...patch, key: '', clearKey: false } : patch;
    setDraft((prev) => ({
      ...prev,
      providers: {
        ...prev.providers,
        [active]: { ...prev.providers[active], ...next },
      },
    }));
    if ('endpoint' in patch) setModels((prev) => ({ ...prev, [active]: [] }));
    setNotice(null);
  }
  function addProvider() {
    const id = 's' + Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
    setDraft((prev) => ({
      ...prev,
      providers: {
        ...prev.providers,
        [id]: {
          name: '',
          endpoint: '',
          model: '',
          temperature: null,
          key: '',
          storage: initial.keychain ? 'keychain' : initial.file ? 'file' : 'session',
          clearKey: false,
        },
      },
    }));
    setActive(id);
    setNotice(null);
  }
  function removeProvider() {
    setDraft((prev) => {
      const providers = { ...prev.providers };
      const roles = { ...prev.roles };
      const roleProviders = { ...prev.roleProviders };
      delete providers[active];
      for (const [role, pid] of Object.entries(roleProviders)) {
        if (pid === active) {
          delete roleProviders[role];
          delete roles[role];
        }
      }
      const defaultProvider = draft.defaultProvider === active ? '' : draft.defaultProvider;
      return { ...prev, providers, roles, roleProviders, defaultProvider };
    });
    setActive('');
    setNotice(null);
  }
  function reset() {
    setDraft({ ...editable(initial, true), ...blankCredentials() });
    setActive('');
    setModels({});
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
  async function submit(action, role) {
    setNotice(null);
    setLoading(role || action);
    try {
      const defaultStorage = initial.keychain ? 'keychain' : initial.file ? 'file' : 'session';
      const data = {
        ...draft,
        version: initial.version,
        testRole: role,
        targetProvider: role ? draft.roleProviders[role] || '' : active,
      };
      // The select only records a value once changed, so send the option it displays.
      if (data.key && !data.storage) data.storage = defaultStorage;
      data.providers = Object.fromEntries(
        Object.entries(data.providers).map(([id, p]) => [
          id,
          p.key && !p.storage ? { ...p, storage: defaultStorage } : p,
        ])
      );
      if (action === 'models' && !active && !data.model.trim()) data.model = initial.model;
      const result = await serialRequest('/settings' + (action === 'save' ? '' : '/' + action), data);
      if (action === 'save') {
        onSaved(result);
        return;
      }
      if (action === 'models') {
        setModels((prev) => ({ ...prev, [active]: result.models }));
        setNotice({ text: '已获取 ' + result.models.length + ' 个模型，可在下拉列表中选择，或继续手动填写模型 ID。' });
      } else {
        setNotice({ text: (role || (active ? '此服务' : '默认模型')) + '已成功返回文本。' });
      }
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
            <ServiceEditor
              initial={initial}
              draft={draft}
              update={active ? updateProvider : updateRoot}
              setDefault={(pid) => updateRoot({ defaultProvider: pid })}
              active={active}
              switchTo={(pid) => {
                setActive(pid);
                setNotice(null);
              }}
              add={addProvider}
              remove={removeProvider}
              submit={submit}
              loading={loading}
              number={number}
              showRoles={() => setTab(1)}
              modelChoices={modelChoices}
            />
          )}
          {tab === 1 && (
            <RoleEditor
              initial={initial}
              draft={draft}
              update={(patch) => {
                setDraft((prev) => ({ ...prev, ...patch }));
                setNotice(null);
              }}
              submit={submit}
              loading={loading}
              showServices={() => setTab(0)}
              recommend={(count) =>
                setNotice({
                  text: count
                    ? `已为 ${count} 个未配置角色填入建议，请核对后保存。`
                    : '没有可自动填入的建议；请先添加对应官方服务。',
                })
              }
            />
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
