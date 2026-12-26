// ==UserScript==
// @name         TLRD 站点加速桥
// @namespace    https://ytpdre.github.io/empr/docs/tlrd/
// @version      1.0.0
// @description  为 TLRD 七模型页面提供跨域 Range 取流：装脚本后可从 AtomGit 与 GitHub 镜像站分段并发直取 GLB，不再受 CORS 限制。
// @author       marvis
// @match        https://ytpdre.github.io/empr/*
// @match        https://atomgit.com/aztcd/motion/*
// @match        https://atomgit.com/aztcd/motion/tree/main/pages/tlrd*
// @match        https://atomgit.com/aztcd/motion/releases/tlrd*
// @grant        GM_xmlhttpRequest
// @connect      atomgit.com
// @connect      file-cdn.gitcode.com
// @connect      raw.atomgit.com
// @connect      github.com
// @connect      objects.githubusercontent.com
// @connect      github.fxxk.dedyn.io
// @connect      gh.jsdelivr.fyi
// @connect      gh-proxy.com
// @run-at       document-start
// ==/UserScript==

(function () {
  'use strict';
  var TIMEOUT = 120000;

  function gm(url, start, end) {
    return new Promise(function (res, rej) {
      GM_xmlhttpRequest({
        method: 'GET',
        url: url,
        headers: { 'Range': 'bytes=' + start + '-' + end },
        responseType: 'arraybuffer',
        timeout: TIMEOUT,
        onload: function (r) {
          if (r.status !== 206 && r.status !== 200) return rej(new Error('HTTP ' + r.status));
          var b = r.response;
          if (!b || !b.byteLength) return rej(new Error('空响应'));
          res(b);
        },
        onerror: function () { rej(new Error('网络错误')); },
        ontimeout: function () { rej(new Error('超时')); },
        onabort: function () { rej(new Error('中止')); }
      });
    });
  }

  var api = {
    version: '1.0.0',
    // 取任意字节区间，返回 ArrayBuffer
    getRange: function (url, start, end) { return gm(url, start, end); },
    // 探测单个源是否可用（取首字节）
    probe: function (url) {
      return gm(url, 0, 0).then(function (b) { return b.byteLength > 0; }).catch(function () { return false; });
    }
  };

  try { unsafeWindow.__tlrdBridge = api; } catch (e) { /* noop */ }
  try { window.__tlrdBridge = api; } catch (e) { /* noop */ }
})();