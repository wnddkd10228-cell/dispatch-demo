// 공통 자바스크립트

// 플래시 메시지 5초 후 자동 사라짐
document.addEventListener('DOMContentLoaded', function () {
  setTimeout(function () {
    document.querySelectorAll('.flash-container .alert').forEach(function (el) {
      try {
        const bsAlert = bootstrap.Alert.getOrCreateInstance(el);
        bsAlert.close();
      } catch (e) {
        el.style.display = 'none';
      }
    });
  }, 5000);

  // 정렬 가능한 테이블 자동 설정
  document.querySelectorAll('table[data-sortable]').forEach(initSortableTable);
});

// 클릭 정렬: <th data-sort="text|num"> 가 붙은 헤더를 클릭하면 그 열 기준으로 정렬
function initSortableTable(table) {
  const headers = table.querySelectorAll('thead th[data-sort]');
  headers.forEach((th, idx) => {
    // 실제 컬럼 인덱스(헤더 안에서의 위치)
    const colIndex = Array.from(th.parentNode.children).indexOf(th);
    th.style.cursor = 'pointer';
    th.title = '클릭하여 정렬';
    // 정렬 표시용 화살표 영역
    const arrow = document.createElement('span');
    arrow.className = 'sort-arrow';
    arrow.textContent = '';
    th.appendChild(arrow);

    th.addEventListener('click', function () {
      const type = th.getAttribute('data-sort');
      // 현재 방향 토글 (asc → desc → asc ...)
      let dir = th.getAttribute('data-dir') === 'asc' ? 'desc' : 'asc';
      // 다른 헤더 표시 초기화
      headers.forEach(h => {
        h.removeAttribute('data-dir');
        const a = h.querySelector('.sort-arrow');
        if (a) a.textContent = '';
      });
      th.setAttribute('data-dir', dir);
      arrow.textContent = dir === 'asc' ? ' ▲' : ' ▼';

      sortTableByColumn(table, colIndex, type, dir);
    });
  });
}

function sortTableByColumn(table, colIndex, type, dir) {
  const tbody = table.querySelector('tbody');
  // 데이터가 없을 때의 안내 행(예: colspan)은 건드리지 않음
  const rows = Array.from(tbody.querySelectorAll('tr')).filter(
    tr => tr.querySelectorAll('td').length > colIndex
  );
  if (rows.length < 2) return;

  const getVal = (tr) => {
    const cell = tr.querySelectorAll('td')[colIndex];
    if (!cell) return '';
    // data-value 가 있으면 우선 사용 (정렬용 원본값)
    const dv = cell.getAttribute('data-value');
    return (dv !== null ? dv : cell.textContent).trim();
  };

  rows.sort((a, b) => {
    let va = getVal(a), vb = getVal(b);
    let cmp;
    if (type === 'num') {
      const na = parseFloat(va.replace(/[^0-9.\-]/g, '')) || 0;
      const nb = parseFloat(vb.replace(/[^0-9.\-]/g, '')) || 0;
      cmp = na - nb;
    } else {
      cmp = va.localeCompare(vb, 'ko');
    }
    return dir === 'asc' ? cmp : -cmp;
  });

  rows.forEach(tr => tbody.appendChild(tr));
}
