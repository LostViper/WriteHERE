import React, { useState } from 'react';
import { Add, KeyboardArrowRight } from '@mui/icons-material';

const keyLabels = {
  keychain: '已存入本机钥匙串',
  file: '已加密保存到本机文件',
  session: '仅本次服务有效',
  environment: '使用环境变量',
  none: '尚未配置密钥',
};

const examples = [
  ['DeepSeek', 'https://api.deepseek.com', 'deepseek-chat'],
  ['阿里云百炼', 'https://dashscope.aliyuncs.com/compatible-mode/v1', 'qwen-max'],
  ['Kimi', 'https://api.moonshot.cn/v1', 'kimi-k2-0711-preview'],
];

const jobs = {
  总编: '开书提案、章节规划和场景安排',
  主笔: '起草正文、审后修订和选段重写',
  人物推演: '按角色已知信息推演动机和行动',
  设定与考据: '核对资料、时代和专业约束',
  连续性编辑: '检查剧情、数字、因果和人物知情范围',
  卷末复核: '独立核验卷末目标和正文依据',
  试读: '判断悬念、节奏和追读意愿',
  文风审稿: '指出可定位的语言问题',
  文风分析: '对比样稿、作者改稿和反馈',
  审美学习: '从反馈提炼写作偏好',
  创作复盘: '每五章回顾写法与问题',
};

// Conservative public model IDs; users can fetch the current list from each provider.
const recommendations = {
  总编: ['DeepSeek', 'deepseek-chat'],
  主笔: ['阿里云百炼', 'qwen-max'],
  人物推演: ['阿里云百炼', 'qwen-plus'],
  设定与考据: ['Kimi', 'kimi-k2-0711-preview'],
  连续性编辑: ['DeepSeek', 'deepseek-chat'],
  卷末复核: ['DeepSeek', 'deepseek-reasoner'],
  试读: ['阿里云百炼', 'qwen-plus'],
  文风审稿: ['Kimi', 'kimi-k2-0711-preview'],
  文风分析: ['DeepSeek', 'deepseek-chat'],
  审美学习: ['DeepSeek', 'deepseek-chat'],
  创作复盘: ['DeepSeek', 'deepseek-chat'],
};

const normalized = (value) => value.trim().replace(/\/+$/, '').replace(/\/chat\/completions$/, '');

function matches(address, vendor) {
  try {
    const url = new URL(address);
    if (url.protocol !== 'https:') return false;
    if (vendor === '阿里云百炼') {
      return url.hostname === 'dashscope.aliyuncs.com' || url.hostname.endsWith('.maas.aliyuncs.com');
    }
    return url.hostname === new URL(examples.find(([name]) => name === vendor)[1]).hostname;
  } catch {
    return false;
  }
}

export function defaultService(prefs) {
  return prefs.providers?.[prefs.defaultProvider] || prefs;
}

export function modelRoute(prefs, role) {
  const model = prefs.roles[role];
  const service = model && prefs.providers?.[prefs.roleProviders?.[role]];
  const fallback = defaultService(prefs);
  const selected = service || fallback;
  return {
    model: model || selected.model || prefs.model,
    host: new URL(selected.endpoint).hostname,
    service: service?.name || (fallback !== prefs ? fallback.name : '默认服务'),
    independent: !!service || fallback !== prefs,
    configured: selected.configured,
  };
}

export function ServiceEditor({initial, draft, update, setDefault, active, switchTo, add, remove, submit, loading, number, showRoles, modelChoices}) {
  const profile = active ? draft.providers[active] : draft;
  const original = active ? initial.providers[active] : initial;
  const hasSaved = ['keychain','file','session'].includes(original?.source);
  const changed = normalized(profile.endpoint) !== original?.endpoint;
  const [confirm, setConfirm] = useState(false);
  const affected = Object.keys(draft.roles).filter(r=>draft.roleProviders[r]===active);
  const defaultId = draft.defaultProvider || '';
  const defaultServiceName = defaultId ? (draft.providers[defaultId]?.name || '新服务') : '内置服务';
  const defaultModelName = defaultId ? (draft.providers[defaultId]?.model || draft.model) : draft.model;
  function applyExample([name,endpoint,model]) {
    update({name,endpoint,model});
  }
  return <>
    <div className="wh-service-select">
      <select aria-label="管理服务" value={active} onChange={e=>{setConfirm(false);switchTo(e.target.value)}}>
        <option value="">内置服务 · {draft.model}{defaultId ? '' : '（当前默认）'}</option>
        {Object.entries(draft.providers).map(([id,p])=><option key={id} value={id}>{p.name || '新服务'}{id===defaultId ? '（当前默认）' : ''}</option>)}
      </select>
      <button className="wh-outline" onClick={add}><Add/>添加服务</button>
    </div>
    <div className="wh-key-row wh-default-row">
      <span>默认服务：{defaultServiceName} · {defaultModelName}。未单独指定的角色都使用它。</span>
      {active ? (active !== defaultId && <button onClick={()=>setDefault(active)}>将「{profile.name || '新服务'}」设为默认服务</button>)
        : (defaultId && <button onClick={()=>setDefault('')}>改回内置服务</button>)}
    </div>
    {!active && <button className="wh-role-link" onClick={showRoles}>按角色选择模型 · 已指定 {Object.keys(draft.roles).length} 个角色 <KeyboardArrowRight/></button>}
    {active && <>
      <label>服务名称
        <input aria-label="服务名称" maxLength={60} value={profile.name} onChange={e=>update({name:e.target.value})} placeholder="例如，百炼北京"/>
      </label>
      {!original && !profile.endpoint && <div className="wh-provider-examples">
        {examples.map(example=><button key={example[0]} onClick={()=>applyExample(example)}>{example[0]}</button>)}
      </div>}
    </>}
    <label>接口地址（Base URL）
      <input aria-label="接口地址" type="url" value={profile.endpoint} maxLength={500} onChange={e=>update({endpoint:e.target.value})} placeholder="https://api.openai.com/v1"/>
    </label>
    <p>使用 OpenAI 兼容接口，自动追加 /chat/completions。百炼请核对工作空间和地域。</p>
    <label>API Key
      <input aria-label="服务密钥" type="password" autoComplete="new-password" value={profile.key || ''} maxLength={2048}
        placeholder={changed ? '请填写此服务的独立密钥' : profile.clearKey ? '保存后移除原密钥' : hasSaved ? '留空保留原密钥，输入新值替换' : '本机免密服务可留空'}
        onChange={e=>update({key:e.target.value,clearKey:false})}/>
    </label>
    {profile.key ? (
      <label>密钥保存方式
        <select value={profile.storage || (initial.keychain ? 'keychain':initial.file ? 'file':'session')} onChange={e=>update({storage:e.target.value})}>
          {initial.keychain && <option value="keychain">macOS 钥匙串 · 重启后仍可用</option>}
          {initial.file && <option value="file">本机文件 · 加密保存，重启后仍可用</option>}
          <option value="session">仅本次服务 · 后端退出后清除</option>
        </select>
      </label>
    ) : (
      <div className="wh-key-row">
        <span>{changed ? hasSaved ? '保存新地址会清除旧地址的密钥。' : '不会沿用其他服务的密钥。' : profile.clearKey ? '保存时将移除本机密钥' : keyLabels[original?.source || 'none']}</span>
        {hasSaved && !changed && <button onClick={()=>update({clearKey:!profile.clearKey})}>{profile.clearKey?'撤销移除':'移除密钥'}</button>}
      </div>
    )}
    <div className="wh-model-row">
      <label>{active?'服务常用模型（可选）':'默认模型'}
        <input list={'wh-models-'+active} aria-label={active?'服务常用模型':'默认模型'} value={profile.model} maxLength={200} autoComplete="off"
          onChange={e=>update({model:e.target.value})} placeholder="填写服务商提供的模型 ID" />
      </label>
      {modelChoices.length > 0 && <select className="wh-model-picker" aria-label={active?'选择服务模型':'选择默认模型'}
        value={modelChoices.includes(profile.model)?profile.model:''} onChange={e=>update({model:e.target.value})}>
        {!modelChoices.includes(profile.model) && <option value="">选择已有模型</option>}
        {modelChoices.map(model=><option key={model} value={model}>{model}</option>)}
      </select>}
      <button className="wh-outline" onClick={()=>submit('models')}>{loading==='models'?'获取中…':'获取模型'}</button>
    </div>
    {!active ? <div className="wh-set-pair">
       {number('timeout','单次请求超时（秒）',10,600)}
       {number('temperature','采样温度（可选）',0,2,0.1)}
    </div> : <>
      <div className="wh-set-pair">
        <label>服务采样温度（可选）
          <input aria-label="服务采样温度" type="number" min={0} max={2} step={0.1} value={profile.temperature ?? ''}
            placeholder={draft.temperature == null ? '沿用模型默认值' : '跟随全局 ' + draft.temperature}
            onChange={e=>update({temperature:e.target.value === '' ? null : Number(e.target.value)})} />
        </label>
      </div>
      <p>留空时跟随全局采样温度。选择此服务时会填入常用模型。更换常用模型不会改写已分配的角色。</p>
    </>}
    <div className="wh-model-row wh-test-row">
      <button className="wh-outline" onClick={()=>submit('test')}>{loading==='test'?'连接中…':'测试连接'}</button>
      <span>仅发送简短测试，可能产生少量费用。不会发送书稿。</span>
    </div>
    {active && <div className="wh-service-remove">
      {confirm && <p>{affected.length ? affected.join('、')+' 将改用统一模型。' : ''}保存设置后会移除此服务及其密钥。</p>}
      <div>
        <button onClick={()=>confirm?remove():setConfirm(true)}>{confirm?'确认移除':'移除服务'}</button>
        {confirm && <button onClick={()=>setConfirm(false)}>保留</button>}
      </div>
    </div>}
  </>;
}

export function RoleEditor({initial, draft, update, submit, loading, showServices, recommend}){
  const services = [['',draft],...Object.entries(draft.providers)];
  const fallback = defaultService(draft);
  const defaultModel = fallback.model || draft.model;
  function assign(role,pid,model,heat){
    const roles={...draft.roles}, roleProviders={...draft.roleProviders}, roleTemperatures={...draft.roleTemperatures};
    if(model.trim()) roles[role]=model; else {delete roles[role]; delete roleTemperatures[role];}
    if(pid) roleProviders[role]=pid; else delete roleProviders[role];
    if(heat==null || heat==='') delete roleTemperatures[role]; else roleTemperatures[role]=Number(heat);
    update({roles,roleProviders,roleTemperatures});
  }
  function fillSuggestions(){
    const roles={...draft.roles}, roleProviders={...draft.roleProviders};
    let count=0;
    for(const role of initial.roleNames){
      if(roles[role] || !recommendations[role])continue;
      const [vendor,model]=recommendations[role];
      const target=services.find(([,p])=>matches(p.endpoint,vendor));
      if(!target)continue;
      if(target[0]) roleProviders[role]=target[0];
      roles[role]=model;
      count++;
    }
    update({roles,roleProviders});
    recommend(count);
  }
  const names=[...Object.keys(jobs).filter(r=>initial.roleNames.includes(r)),...initial.roleNames.filter(r=>!jobs[r])];
  return <>
    <div className="wh-route-summary">
      <div><strong>默认服务</strong>
        <select aria-label="默认服务" value={draft.defaultProvider||''} onChange={e=>update({defaultProvider:e.target.value})}>
          <option value="">内置服务 · {draft.model}</option>
          {Object.entries(draft.providers).map(([id,p])=><option key={id} value={id}>{p.name} · {p.model||'未设常用模型'}</option>)}
        </select>
        <p>未单独指定的角色使用此服务及模型。已独立指定的角色不受影响，调用失败时不会改用其他服务。</p>
      </div>
      <button className="wh-outline" onClick={showServices}>管理服务</button>
    </div>
    <details className="wh-model-advice">
      <summary>中文长篇 · 推荐分工</summary>
      <p>建议用千问写正文、DeepSeek 把关逻辑、Kimi 对照资料和审稿。考据角色只读取提供的资料，不会自动联网。</p>
      {Object.entries(recommendations).map(([role,[,id]])=><div key={role}><span>{role}</span><code>{id}</code></div>)}
      <p>其余角色可沿用统一模型。仅填入已添加的官方服务，保留现有分工。模型 ID 会随服务商更新，请以“获取模型”或控制台为准，保存后生效。</p>
      <button className="wh-outline" onClick={fillSuggestions}>为未配置角色填入建议</button>
    </details>
    <div className="wh-route-heading"><strong>已指定 {Object.keys(draft.roles).length} / {names.length}</strong>
      <button onClick={()=>update({roles:{},roleProviders:{},roleTemperatures:{}})}>全部跟随默认模型</button></div>
    <p>测试只发送简短消息，可能产生费用。保存后，各服务会收到所选角色需要的书稿和资料。温度留空时跟随所属服务，服务也未设置时跟随全局温度。</p>
    {names.map(role=>{
      const pid=draft.roleProviders[role]||'';
      const model=draft.roles[role]||'';
      const serviceHeat=pid ? draft.providers[pid].temperature : draft.temperature;
      const heat=draft.roleTemperatures[role];
      const heatHint=heat!=null ? '' : serviceHeat!=null ? '跟随服务 '+serviceHeat : draft.temperature!=null ? '跟随全局 '+draft.temperature : '温度';
      return <section key={role} className="wh-route-row">
        <div className="wh-route-label"><strong>{role}</strong><span>{jobs[role]}</span></div>
        <div className="wh-route-fields">
          <select value={pid} aria-label={role+'服务'} onChange={e=>{
            const id=e.target.value;
            assign(role,id,id?draft.providers[id].model:'');
          }}>
            {services.map(([id,profile])=><option key={id} value={id}>{id?profile.name||'新服务':'默认服务 · '+defaultModel}</option>)}
          </select>
          <input aria-label={role+'模型'} value={model} list={'wh-models-'+pid} autoComplete="off" maxLength={200} placeholder={pid?'填写模型 ID':'跟随 '+defaultModel} onChange={e=>assign(role,e.target.value.trim()?pid:'',e.target.value,draft.roleTemperatures[role])}/>
          <input aria-label={role+'温度'} className="wh-route-heat" type="number" min={0} max={2} step={0.1} value={heat ?? ''} placeholder={heatHint} disabled={!model} title="角色采样温度"
            onChange={e=>assign(role,pid,model,e.target.value)}/>
          <button className="wh-outline" aria-label={'测试'+role} onClick={()=>submit('test',role)}>{loading===role?'测试中':'测试'}</button>
        </div>
        {pid && !model && <small>尚未填写模型，保存时将跟随统一模型。</small>}
      </section>
    })}
  </>;
}
