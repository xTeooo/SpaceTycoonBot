// Route stamp. Hold 1 = scaled look. Hold 2 = every other key, including
// keys held together. Tap 3 = hit snippet and the next segment.
(function () {
  'use strict';

  var enabled = false;
  var seen = 0;
  var section = null;
  var seg = 1;
  var poll = null;
  var applying = false;

  function ws() { return window._mfmMainWs || null; }

  function esc(v) {
    return String(v).replace(/&/g, '&' + 'amp;').replace(/</g, '&' + 'lt;').replace(/>/g, '&' + 'gt;');
  }
  function num(name, v) {
    return '<value name="' + name + '"><block type="math_number"><field name="NUM">' + esc(v) + '</field></block></value>';
  }
  function keyBlock(type, name) {
    return '<block type="' + type + '"><value name="KEY"><block type="pcr_key"><field name="KEY">' + esc(name) + '</field></block></value></block>';
  }
  function delayBlock(ms) {
    return '<block type="mfm_delay">' + num('MS', ms) + '</block>';
  }
  function chain(parts) {
    if (!parts.length) return '';
    var xml = parts[parts.length - 1];
    for (var i = parts.length - 2; i >= 0; i--) {
      var cut = parts[i].lastIndexOf('</block>');
      xml = parts[i].slice(0, cut) + '<next>' + xml + '</next></block>';
    }
    return xml;
  }
  function aimXml(x, y) {
    var move = '<block type="mfm_scaled_move"><field name="MS">0</field>'
      + '<value name="POINT"><block type="pcr_point_xy">' + num('X', x) + num('Y', y) + '</block></value></block>';
    return chain([move, delayBlock(100)]);
  }
  function seqXml(steps) {
    var parts = [];
    (steps || []).forEach(function (s) {
      var name = (window.MFM_VK_NAME && window.MFM_VK_NAME[s.vk]) || '';
      if (s.ms > 0) parts.push(delayBlock(s.ms));
      if (!name) return;
      parts.push(keyBlock(s.down ? 'mfm_key_down' : 'mfm_key_up', name));
    });
    if (!parts.length) return '';
    return chain(parts);
  }
  function hitXml() {
    var down = '<block type="mfm_mouse_down"><value name="BUTTON"><block type="pcr_mouse"><field name="BUTTON">left</field></block></value></block>';
    var up = '<block type="mfm_mouse_up"><value name="BUTTON"><block type="pcr_mouse"><field name="BUTTON">left</field></block></value></block>';
    var body = chain([down, delayBlock(500), up]);
    return '<block type="mfm_section"><field name="TEXT">hit</field><field name="COLOUR">#990000</field><statement name="DO">'
      + body + '</statement></block>';
  }
  function centerXml() {
    return '<block type="mfm_center_mouse"><field name="TARGET">rock</field></block>';
  }
  function sectionXml(name) {
    return '<block type="mfm_section"><field name="TEXT">' + esc(name) + '</field></block>';
  }

  function lastOf(b) {
    while (b && b.getNextBlock && b.getNextBlock()) b = b.getNextBlock();
    return b;
  }

  function drop(conn, inner) {
    var w = ws();
    if (!w || !conn) return null;
    var doc = new DOMParser().parseFromString('<xml>' + inner + '</xml>', 'text/xml');
    var ids = [];
    try { ids = Blockly.Xml.domToWorkspace(doc.documentElement, w) || []; } catch (e) { return null; }
    var top = null;
    for (var i = 0; i < ids.length; i++) {
      var b = w.getBlockById(ids[i]);
      if (b && b.previousConnection && !b.previousConnection.isConnected()) { top = b; break; }
    }
    if (!top) return null;
    try { conn.connect(top.previousConnection); } catch (e2) { return null; }
    return top;
  }

  function hatConn() {
    var w = ws();
    if (!w) return null;
    var tops = w.getTopBlocks(false);
    var hat = null;
    for (var i = 0; i < tops.length; i++) if (tops[i].type === 'mfm_hat') { hat = tops[i]; break; }
    if (!hat || !hat.getInput('DO')) return null;
    var first = hat.getInputTargetBlock('DO');
    if (!first) return hat.getInput('DO').connection;
    var last = lastOf(first);
    return last && last.nextConnection;
  }

  function ensureSection() {
    if (section && section.workspace && !section.disposed) return section;
    section = null;
    var conn = hatConn();
    var made = drop(conn, sectionXml(String(seg)));
    section = made;
    return section;
  }

  function insideConn() {
    var sec = ensureSection();
    if (!sec || !sec.getInput('DO')) return null;
    var first = sec.getInputTargetBlock('DO');
    if (!first) return sec.getInput('DO').connection;
    var last = lastOf(first);
    return last && last.nextConnection;
  }

  function apply(ev) {
    if (ev.op === 'aim') {
      drop(insideConn(), aimXml(ev.x || 0, ev.y || 0));
    } else if (ev.op === 'seq') {
      var xml = seqXml(ev.steps || []);
      if (xml) drop(insideConn(), xml);
    } else if (ev.op === 'center') {
      drop(insideConn(), centerXml());
    } else if (ev.op === 'hit') {
      drop(insideConn(), hitXml());
      if (section && section.nextConnection) {
        var gap = drop(section.nextConnection, delayBlock(250));
        seg += 1;
        section = null;
        if (gap && gap.nextConnection) section = drop(gap.nextConnection, sectionXml(String(seg)));
        else ensureSection();
      }
    }
    if (window.__mfmSchedulePush) window.__mfmSchedulePush();
  }

  function sectionNum(b) {
    if (!b || b.type !== 'mfm_section') return 0;
    var t = String(b.getFieldValue('TEXT') || '').trim();
    if (!/^\d+$/.test(t)) return 0;
    return parseInt(t, 10);
  }

  function walkStatements(block, visit) {
    var b = block;
    while (b) {
      visit(b);
      var inputs = b.inputList || [];
      for (var i = 0; i < inputs.length; i++) {
        var inp = inputs[i];
        var isStmt = inp.type === (Blockly.inputTypes && Blockly.inputTypes.STATEMENT);
        if (!isStmt && inp.connection && inp.connection.type === Blockly.NEXT_STATEMENT) isStmt = true;
        if (!isStmt || !inp.connection) continue;
        var child = inp.connection.targetBlock();
        if (child) walkStatements(child, visit);
      }
      b = b.getNextBlock();
    }
  }

  function pickContinue() {
    section = null;
    seg = 1;
    var w = ws();
    if (!w) return;
    var tops = w.getTopBlocks(false);
    var hat = null;
    for (var i = 0; i < tops.length; i++) if (tops[i].type === 'mfm_hat') { hat = tops[i]; break; }
    if (!hat || !hat.getInput('DO')) return;
    var nums = [];
    walkStatements(hat.getInputTargetBlock('DO'), function (b) {
      if (sectionNum(b)) nums.push(b);
    });
    if (!nums.length) return;
    var last = nums[nums.length - 1];
    if (!last.getInputTargetBlock('DO')) {
      seg = sectionNum(last);
      section = last;
      return;
    }
    var max = 0;
    nums.forEach(function (b) { var n = sectionNum(b); if (n > max) max = n; });
    seg = max + 1;
  }

  function setBtn() {
    var b = document.getElementById('stampBtn');
    if (!b) return;
    b.classList.toggle('on', enabled);
    b.textContent = enabled ? ('Route on · ' + seg) : 'Route off';
  }

  function stopPoll() {
    if (poll) clearInterval(poll);
    poll = null;
  }

  function startPoll() {
    stopPoll();
    poll = setInterval(function () {
      if (!enabled || applying) return;
      fetch('/me/api/stamp/status').then(function (r) { return r.json(); }).then(function (d) {
        if (!enabled || !d || !d.events) return;
        var fresh = d.events.filter(function (e) { return e.n > seen; });
        if (!fresh.length) return;
        fresh.sort(function (a, b) { return a.n - b.n; });
        applying = true;
        try {
          fresh.forEach(function (e) { seen = e.n; apply(e); });
        } finally {
          applying = false;
        }
        setBtn();
      }).catch(function () {});
    }, 150);
  }

  function arm(on) {
    if (on) pickContinue();
    var opts = { method: 'POST' };
    if (on) {
      opts.headers = { 'Content-Type': 'application/json' };
      opts.body = JSON.stringify({ segment: seg });
    }
    fetch(on ? '/me/api/stamp/arm' : '/me/api/stamp/cancel', opts).then(function (r) { return r.json(); }).then(function (d) {
      if (!on) {
        enabled = false;
        stopPoll();
        setBtn();
        return;
      }
      enabled = !!(d && d.enabled);
      if (enabled) {
        if (d.segment) seg = d.segment;
        fetch('/me/api/stamp/status').then(function (r2) { return r2.json(); }).then(function (s) {
          seen = (s && s.seq) || 0;
        }).catch(function () {});
        startPoll();
      } else {
        stopPoll();
      }
      setBtn();
    }).catch(function () { enabled = false; setBtn(); });
  }

  function bind() {
    var b = document.getElementById('stampBtn');
    if (!b || b._bound) return !!b;
    b._bound = true;
    b.addEventListener('click', function () { arm(!enabled); });
    window.addEventListener('pagehide', function () {
      if (enabled) { try { navigator.sendBeacon('/me/api/stamp/cancel', '{}'); } catch (e) {} }
    });
    return true;
  }
  if (!bind()) window.addEventListener('load', bind);
})();
