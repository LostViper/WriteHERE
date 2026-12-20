import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { serialRequest } from '../utils/api';
import StudioSettings from './StudioSettings';

jest.mock('../utils/api', () => ({serialRequest: jest.fn()}));

const defaults = {model:'standard', endpoint:'https://standard.test/v1', roles:{},roleProviders:{},providers:{}, defaultProvider:'', roleTemperatures:{}, temperature:null, timeout:180};
const initial = {
  ...defaults, version:1, keychain:true, source:'keychain', roleNames:['总编','主笔','连续性编辑'], defaults,
  providers:{writer:{name:'百炼',endpoint:'https://writer.test/v1',source:'keychain',model:'qwen4-max'}},
  roles:{'总编':'planner'},
};
let root, container;
const find = label => document.querySelector('[aria-label="'+label+'"]');
const button = text => [...document.querySelectorAll('button')].find(b=>b.textContent.trim()===text);
async function click(el){
  expect(el).toBeTruthy();
  await act(async()=>{el.click()});
}
function change(el,value){
  expect(el).toBeTruthy();
  act(()=>{
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el),'value').set.call(el,value);
    el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}));
  });
}
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT=true;
  serialRequest.mockReset().mockResolvedValue({ok:true});
  container=document.createElement('div');
  document.body.appendChild(container);
  root=createRoot(container);
  act(()=>root.render(<StudioSettings initial={initial} startTab={1} onClose={()=>{}} onSaved={()=>{}} />));
});
afterEach(()=>{
  act(()=>root.unmount());
  container.remove();
  delete globalThis.IS_REACT_ACT_ENVIRONMENT;
});

test('pick a provider, probe a role and persist both same-service and alternate-service overrides',async()=>{
  expect(find('总编模型')?.value).toBe('planner');
  change(find('主笔服务'),'writer');
  expect(find('主笔模型').value).toBe('qwen4-max');
  change(find('主笔模型'),'custom');
  await click(find('测试主笔'));
  expect(serialRequest).toHaveBeenLastCalledWith('/settings/test',expect.objectContaining({
    testRole:'主笔',roles:{'总编':'planner','主笔':'custom'},roleProviders:{'主笔':'writer'}
  }));
  await click(button('保存设置'));
  expect(serialRequest).toHaveBeenLastCalledWith('/settings',expect.objectContaining({
    roles:{'总编':'planner','主笔':'custom'},roleProviders:{'主笔':'writer'}
  }));
});
test('an empty model returns to the unified service and reset clears every assignment',async()=>{
  change(find('主笔服务'),'writer');
  change(find('主笔模型'),'  ');
  expect(find('主笔服务').value).toBe('');
  await click(button('全部跟随默认模型'));
  await click(button('保存设置'));
  expect(serialRequest).toHaveBeenCalledWith('/settings', expect.objectContaining({roles:{},roleProviders:{}}));
});
test('default service credentials and model are preserved in the submitted draft',async()=>{
  await click(button('模型服务'));
  change(find('服务密钥'),'primary-secret');
  change(find('默认模型'),'deepseek-chat');
  await click(button('保存设置'));
  expect(serialRequest).toHaveBeenLastCalledWith('/settings',expect.objectContaining({
    key:'primary-secret',model:'deepseek-chat',storage:'keychain'
  }));
});
test('default service can select any fetched model without auto-selecting the first',async()=>{
  await click(button('模型服务'));
  serialRequest.mockResolvedValueOnce({models:['first-model','second-model']});
  await click(button('获取模型'));
  expect(find('默认模型').value).toBe('standard');
  change(find('选择默认模型'),'second-model');
  expect(find('默认模型').value).toBe('second-model');
  await click(button('保存设置'));
  expect(serialRequest).toHaveBeenLastCalledWith('/settings',expect.objectContaining({model:'second-model'}));
});
test('a configured provider can become the default service',async()=>{
  change(find('默认服务'),'writer');
  expect(find('主笔模型').placeholder).toBe('跟随 qwen4-max');
  await click(button('保存设置'));
  expect(serialRequest).toHaveBeenLastCalledWith('/settings',expect.objectContaining({defaultProvider:'writer'}));
});
test('the service page shows and changes the default service',async()=>{
  await click(button('模型服务'));
  change(find('管理服务'),'writer');
  expect(find('管理服务').selectedOptions[0].textContent).toBe('百炼');
  await click(button('将「百炼」设为默认服务'));
  expect(find('管理服务').selectedOptions[0].textContent).toBe('百炼（当前默认）');
  change(find('管理服务'),'');
  expect(find('管理服务').selectedOptions[0].textContent).toBe('内置服务 · standard');
  await click(button('改回内置服务'));
  expect(find('管理服务').selectedOptions[0].textContent).toBe('内置服务 · standard（当前默认）');
  change(find('管理服务'),'writer');
  await click(button('将「百炼」设为默认服务'));
  await click(button('保存设置'));
  expect(serialRequest).toHaveBeenLastCalledWith('/settings',expect.objectContaining({defaultProvider:'writer'}));
});
test('service and role temperatures are sent with the saved settings',async()=>{
  change(find('主笔服务'),'writer');
  change(find('主笔温度'),'1.1');
  expect(find('连续性编辑温度').disabled).toBe(true);
  expect(find('总编温度').placeholder).toBe('温度');
  expect(find('主笔温度').value).toBe('1.1');
  await click(button('保存设置'));
  expect(serialRequest).toHaveBeenLastCalledWith('/settings',expect.objectContaining({roleTemperatures:{'主笔':1.1}}));
  await click(button('模型服务'));
  change(find('管理服务'),'writer');
  change(find('服务采样温度'),'0.3');
  await click(button('保存设置'));
  const data=serialRequest.mock.calls.at(-1)[1];
  expect(data.providers.writer.temperature).toBe(0.3);
  expect(data.roleTemperatures).toEqual({'主笔':1.1});
});
test('an untouched storage select submits the option it displays',async()=>{
  act(()=>root.unmount());
  root=createRoot(container);
  act(()=>root.render(<StudioSettings initial={{...initial,keychain:false,file:true}} startTab={0} onClose={()=>{}} onSaved={()=>{}} />));
  change(find('服务密钥'),'file-secret');
  await click(button('保存设置'));
  expect(serialRequest).toHaveBeenLastCalledWith('/settings',expect.objectContaining({key:'file-secret',storage:'file'}));
});
test('a new service has independent credentials, listing and clear-on-endpoint-change', async()=>{
  await click(button('模型服务'));
  await click(button('添加服务'));
  change(find('服务名称'),'单测服务');
  change(find('接口地址'),'https://new.test/v1');
  change(find('服务密钥'),'for-new-service');
  serialRequest.mockResolvedValueOnce({models:['one','two']});
  await click(button('获取模型'));
  const [url,data]=serialRequest.mock.calls[0];
  expect(url).toBe('/settings/models');
  expect(data.targetProvider).toBeTruthy();
  expect(data.providers[data.targetProvider].key).toBe('for-new-service');
  expect(data.key).toBeFalsy();
  change(find('接口地址'),'https://changed.test/v1');
  expect(find('服务密钥').value).toBe('');
  await click(button('保存设置'));
  expect(JSON.stringify(serialRequest.mock.calls.at(-1))).not.toContain('for-new-service');
});
