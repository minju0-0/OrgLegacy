/* Members: the hooks behind Title, Remove and Leave on the roster, and the Home leave dialog. */
(function () {
  'use strict';
  var OL = window.OL; if (!OL) return;
  var $ = function (s, r) { return (r || document).querySelector(s); };

  OL.register('member:title', function (el, d) {
    var dlg = $('#member-title-modal'); if (!dlg) return;
    $('#member-title-form', dlg).action = d.url;
    $('[data-title-member="name"]', dlg).textContent = d.name || 'this member';
    var inp = $('#member-title-input', dlg);
    if (inp) inp.value = d.title || '';
    window.olDialog.open(dlg);
    if (inp) setTimeout(function () { inp.focus(); }, 60);
  });

  OL.register('member:remove', function (el, d) {
    var dlg = $('#member-remove-modal'); if (!dlg) return;
    $('#member-remove-form', dlg).action = d.url;
    $('[data-member="name"]', dlg).textContent = d.name;
    window.olDialog.open(dlg);
  });

  OL.register('member:leave', function () { var dlg = $('#member-leave-modal'); if (dlg) window.olDialog.open(dlg); });

  // Home: the dialog is already there; this is what its "Leave organization" button does.
  OL.register('org:leave-confirm', function (el, d) {
    return OL.post('/organizations/' + encodeURIComponent(d.org) + '/members/leave/', {})
      .then(function (r) { window.location.assign(r.url); });   // the confirmation toast is queued server-side
  });
})();
