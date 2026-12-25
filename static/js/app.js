/* HelpDesk Pro — shared page behaviour. No framework, no dependencies.
   Everything here improves a page that already works without it. */
(function () {
  'use strict';

  // ── Dropdown menus (notifications, account) ──────────────────────
  var openMenu = null;

  function closeMenu() {
    if (!openMenu) return;
    openMenu.button.setAttribute('aria-expanded', 'false');
    openMenu.panel.hidden = true;
    openMenu = null;
  }

  document.querySelectorAll('[data-menu]').forEach(function (button) {
    var panel = document.getElementById(button.getAttribute('aria-controls'));
    if (!panel) return;
    button.addEventListener('click', function (event) {
      event.stopPropagation();
      var wasOpen = openMenu && openMenu.button === button;
      closeMenu();
      if (wasOpen) return;
      panel.hidden = false;
      button.setAttribute('aria-expanded', 'true');
      openMenu = { button: button, panel: panel };
    });
  });

  document.addEventListener('click', function (event) {
    if (openMenu && !openMenu.panel.contains(event.target)) closeMenu();
  });

  // ── Navigation on small screens ──────────────────────────────────
  var band = document.getElementById('band');
  var navToggle = document.querySelector('[data-nav-toggle]');
  if (band && navToggle) {
    navToggle.addEventListener('click', function () {
      var open = band.toggleAttribute('data-nav-open');
      navToggle.setAttribute('aria-expanded', String(open));
    });
  }

  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Escape') return;
    if (openMenu) { var button = openMenu.button; closeMenu(); button.focus(); }
    if (band && band.hasAttribute('data-nav-open')) {
      band.removeAttribute('data-nav-open');
      navToggle.setAttribute('aria-expanded', 'false');
    }
  });

  // ── Dismissible alerts ───────────────────────────────────────────
  document.querySelectorAll('[data-dismiss]').forEach(function (button) {
    button.addEventListener('click', function () {
      var alert = button.closest('.alert');
      if (alert) alert.remove();
    });
  });

  // ── Confirm before a destructive link or button ──────────────────
  document.querySelectorAll('[data-confirm]').forEach(function (el) {
    el.addEventListener('click', function (event) {
      if (!window.confirm(el.getAttribute('data-confirm'))) event.preventDefault();
    });
  });

  // ── Bulk selection on the ticket table ───────────────────────────
  var bulk = document.querySelector('[data-bulk]');
  if (bulk) {
    var selectAll = document.querySelector('[data-select-all]');
    var boxes = Array.prototype.slice.call(document.querySelectorAll('[data-select-row]'));
    var count = bulk.querySelector('[data-bulk-count]');
    var apply = bulk.querySelector('[data-bulk-apply]');

    var refresh = function () {
      var chosen = boxes.filter(function (box) { return box.checked; }).length;
      if (count) {
        count.textContent = chosen
          ? chosen + (chosen === 1 ? ' ticket selected' : ' tickets selected')
          : 'Tick tickets below, then choose an action.';
      }
      if (apply) apply.disabled = chosen === 0;
      if (selectAll) {
        selectAll.checked = chosen > 0 && chosen === boxes.length;
        selectAll.indeterminate = chosen > 0 && chosen < boxes.length;
      }
    };

    if (selectAll) {
      selectAll.addEventListener('change', function () {
        boxes.forEach(function (box) { box.checked = selectAll.checked; });
        refresh();
      });
    }
    boxes.forEach(function (box) { box.addEventListener('change', refresh); });
    refresh();
  }

  // ── Subcategories follow the chosen category ─────────────────────
  var form = document.querySelector('form[data-subcategory-url]');
  if (form) {
    var category = form.querySelector('#id_category');
    var sub = form.querySelector('#id_subcategory');
    var url = form.getAttribute('data-subcategory-url');
    var placeholder = '<option value="">Choose a category first</option>';

    var load = function (keep) {
      if (!category.value) { sub.innerHTML = placeholder; sub.disabled = true; return; }
      sub.disabled = true;
      fetch(url + '?category=' + encodeURIComponent(category.value), { credentials: 'same-origin' })
        .then(function (response) { return response.text(); })
        .then(function (html) {
          sub.innerHTML = html;
          if (keep) sub.value = keep;
          sub.disabled = false;
        })
        .catch(function () { sub.disabled = false; });
    };

    // Third level: details follow the chosen subcategory.
    var detail = form.querySelector('#id_detail');
    var detailUrl = form.getAttribute('data-detail-url');
    var loadDetails = function (keep) {
      if (!detail || !detailUrl) return;
      if (!sub.value) { detail.innerHTML = '<option value="">None</option>'; return; }
      fetch(detailUrl + '?subcategory=' + encodeURIComponent(sub.value), { credentials: 'same-origin' })
        .then(function (response) { return response.text(); })
        .then(function (html) { detail.innerHTML = html; if (keep) detail.value = keep; });
    };

    if (category && sub) {
      var keepDetail = detail ? detail.value : null;
      category.addEventListener('change', function () { load(null); if (detail) detail.innerHTML = '<option value="">None</option>'; });
      sub.addEventListener('change', function () { loadDetails(null); });
      // After a failed submit the chosen values must survive the reload.
      load(sub.value || null);
      if (sub.value) loadDetails(keepDetail);
    }
  }

  // ── Files to add: list them, take a pasted screenshot, and say early what would be refused ─
  var fileBox = document.querySelector('[data-files]');
  if (fileBox && window.DataTransfer) {
    var fileInput = fileBox.querySelector('input[type="file"]');
    var fileList = fileBox.querySelector('[data-file-list]');
    var fileProblem = fileBox.querySelector('[data-file-problem]');
    var endings = fileInput.accept.split(',');
    var maxFiles = Number(fileInput.getAttribute('data-max-files'));
    var maxMb = Number(fileInput.getAttribute('data-max-mb'));
    var chosen = [];
    var previews = [];
    fileBox.classList.add('is-live');

    var sizeText = function (size) {
      return size >= 1048576 ? (size / 1048576).toFixed(1).replace('.0', '') + ' MB' : Math.ceil(size / 1024) + ' KB';
    };

    // The same rules as vats/attachments.py, which decides.
    var refusal = function (file) {
      var ending = (file.name.match(/.(\.[^.]+)$/) || ['', ''])[1].toLowerCase();
      if (endings.indexOf(ending) < 0) return file.name + ' cannot be added. Send a picture, PDF, Word, Excel, PowerPoint or text file.';
      if (!file.size) return file.name + ' is empty.';
      if (file.size > maxMb * 1048576) return file.name + ' is ' + sizeText(file.size) + '. A file can be up to ' + maxMb + ' MB.';
      return '';
    };

    var element = function (tag, className, text) {
      var made = document.createElement(tag);
      made.className = className;
      if (text) made.textContent = text;
      return made;
    };

    var icon = function (name) {
      var holder = document.createElement('span');
      holder.innerHTML = '<svg class="i i-sm" aria-hidden="true" focusable="false"><use href="#i-' + name + '"/></svg>';
      return holder.firstChild;
    };

    var showFiles = function () {
      var sending = new DataTransfer();
      previews.forEach(function (address) { URL.revokeObjectURL(address); });
      previews = [];
      fileList.textContent = '';
      chosen.forEach(function (file, index) {
        sending.items.add(file);
        var row = element('li', refusal(file) ? 'file is-refused' : 'file');
        var line = element('span', 'file-link');
        if (/^image\/(png|jpeg|gif|webp)$/.test(file.type)) {
          row.classList.add('is-picture');
          var picture = document.createElement('img');
          previews.push(picture.src = URL.createObjectURL(file));
          picture.alt = '';
          line.appendChild(picture);
        } else {
          line.appendChild(icon('file-text'));
        }
        line.appendChild(element('span', 'file-name', file.name));
        line.appendChild(element('span', 'file-size', sizeText(file.size)));
        var remove = element('button', 'file-remove');
        remove.type = 'button';
        remove.setAttribute('aria-label', 'Leave out ' + file.name);
        remove.appendChild(icon('x'));
        remove.addEventListener('click', function () { chosen.splice(index, 1); showFiles(); fileInput.focus(); });
        row.appendChild(line);
        row.appendChild(remove);
        fileList.appendChild(row);
      });
      fileInput.files = sending.files;
      fileList.hidden = !chosen.length;

      var reasons = chosen.map(refusal).filter(Boolean);
      if (chosen.length > maxFiles) reasons.unshift('Add up to ' + maxFiles + ' files at a time.');
      fileProblem.querySelector('span').textContent = reasons.join(' ');
      fileProblem.hidden = !reasons.length;
      fileInput.setCustomValidity(reasons[0] || '');      // the browser will not send the form until this is empty
    };

    var addFiles = function (files) {
      Array.prototype.forEach.call(files, function (file) {
        var twice = chosen.some(function (other) { return other.name === file.name && other.size === file.size; });
        if (!twice) chosen.push(file);
      });
      showFiles();
    };

    fileInput.addEventListener('change', function () { addFiles(fileInput.files); });
    document.addEventListener('paste', function (event) {
      var pasted = event.clipboardData && event.clipboardData.files;
      // Copied cells or words also come with a picture of themselves; then the words are what was meant.
      if (!pasted || !pasted.length || event.clipboardData.getData('text/plain')) return;
      event.preventDefault();
      addFiles(Array.prototype.map.call(pasted, function (file) {
        if (file.name !== 'image.png') return file;
        var number = chosen.filter(function (other) { return /^screenshot/.test(other.name); }).length + 1;
        return new File([file], 'screenshot' + (number > 1 ? '-' + number : '') + '.png', { type: file.type });
      }));
    });
  }

  // ── Tooltips for elements that explain themselves on hover/focus ─
  var tip = null;

  function showTip(el) {
    var text = el.getAttribute('data-tip');
    if (!text) return;
    if (!tip) {
      tip = document.createElement('div');
      tip.className = 'tip';
      tip.setAttribute('role', 'tooltip');
      document.body.appendChild(tip);
    }
    tip.textContent = text;
    tip.hidden = false;
    var box = el.getBoundingClientRect();
    var own = tip.getBoundingClientRect();
    // Directly under the element and aligned to its left edge: a one-line tip
    // sits in the row's own bottom margin, clear of the ticket it describes
    // and of the neighbouring rows' labels. Above it when there is no room.
    var left = Math.min(Math.max(8, box.left), window.innerWidth - own.width - 8);
    var top = box.bottom + 6;
    if (top + own.height > window.innerHeight - 8) top = box.top - own.height - 6;
    tip.style.left = left + 'px';
    tip.style.top = top + 'px';
  }

  function hideTip() { if (tip) tip.hidden = true; }

  document.querySelectorAll('[data-tip]').forEach(function (el) {
    el.addEventListener('mouseenter', function () { showTip(el); });
    el.addEventListener('mouseleave', hideTip);
    el.addEventListener('focus', function () { showTip(el); });
    el.addEventListener('blur', hideTip);
  });
  window.addEventListener('scroll', hideTip, { passive: true });
})();
