/**
 * Interactive 3-SVG Controller for Head & Neck Oncology Clinical Findings
 * Supports: Oral Cavity (52 regions), Ventral Tongue & FOM (6 regions), IDL (38 regions).
 * Clicking any anatomical path toggles red selection (#ff2a2a) and persists via AJAX.
 */
(function () {
    const svgCache = {};

    function getCookie(name) {
        let v = null;
        if (document.cookie && document.cookie !== '') {
            for (const c of document.cookie.split(';')) {
                const t = c.trim();
                if (t.startsWith(name + '=')) {
                    v = decodeURIComponent(t.substring(name.length + 1));
                    break;
                }
            }
        }
        return v;
    }

    window.initHnNSvgViewer = function (opts) {
        const container = document.getElementById(opts.containerId);
        const tooltip = document.getElementById(opts.tooltipId);
        const listEl = document.getElementById(opts.listId);
        const meta = opts.regionsMeta || {};
        const markedSet = new Set(opts.markedCodes || []);
        const toggleUrl = opts.toggleUrl;
        const svgUrls = opts.svgUrls;
        let currentKey = opts.initialKey || 'oral_cavity';

        function applyStyles(svgRoot) {
            svgRoot.querySelectorAll('path[id]').forEach(el => {
                const id = el.getAttribute('id');
                if (!meta[id]) return;
                el.style.cursor = 'pointer';
                el.classList.add('hnn-region');
                if (markedSet.has(id)) {
                    el.classList.add('region-marked');
                } else {
                    el.classList.remove('region-marked');
                }
            });
        }

        function updateSummaryList(regionsArr) {
            if (!listEl) return;
            if (regionsArr) {
                markedSet.clear();
                regionsArr.forEach(r => markedSet.add(r.region__region_code));
            }
            const items = Array.from(markedSet).sort().map(code => {
                const m = meta[code];
                const label = m ? `${m.label}${m.side ? ' (' + m.side + ')' : ''}` : code;
                return `<span class="svg-chip">${label} <button type="button" data-unmark="${code}" title="Remove">×</button></span>`;
            });
            listEl.innerHTML = items.length ? items.join(' ') : '<span style="color:#666;">No SVG regions marked yet. Click any anatomical region on the diagram.</span>';
            listEl.querySelectorAll('button[data-unmark]').forEach(btn => {
                btn.addEventListener('click', () => toggleRegion(btn.getAttribute('data-unmark')));
            });
            const cnt = document.getElementById('svgMarkedCount');
            if (cnt) cnt.textContent = markedSet.size;
        }

        function toggleRegion(code) {
            fetch(toggleUrl, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': getCookie('csrftoken') || opts.csrfToken || '',
                },
                body: JSON.stringify({ region_code: code }),
            })
            .then(r => r.json())
            .then(data => {
                if (!data.ok) return;
                if (data.marked) markedSet.add(code);
                else markedSet.delete(code);
                const svgRoot = container.querySelector('svg');
                if (svgRoot) applyStyles(svgRoot);
                updateSummaryList(data.marked_regions);
            })
            .catch(err => console.error('SVG toggle error:', err));
        }

        function bindEvents(svgRoot) {
            svgRoot.style.width = '100%';
            svgRoot.style.height = 'auto';
            svgRoot.style.maxHeight = '640px';
            svgRoot.style.display = 'block';
            svgRoot.querySelectorAll('path[id]').forEach(el => {
                const id = el.getAttribute('id');
                if (!meta[id]) return;
                const info = meta[id];
                el.addEventListener('mouseenter', () => {
                    el.classList.add('region-hover');
                    if (tooltip) {
                        tooltip.textContent = `${info.label}${info.side ? ' (' + info.side + ')' : ''} [${id}]`;
                        tooltip.style.display = 'block';
                    }
                });
                el.addEventListener('mousemove', e => {
                    if (tooltip) {
                        tooltip.style.left = (e.clientX + 14) + 'px';
                        tooltip.style.top = (e.clientY + 14) + 'px';
                    }
                });
                el.addEventListener('mouseleave', () => {
                    el.classList.remove('region-hover');
                    if (tooltip) tooltip.style.display = 'none';
                });
                el.addEventListener('click', e => {
                    e.stopPropagation();
                    toggleRegion(id);
                });
            });
            applyStyles(svgRoot);
        }

        function loadDiagram(key) {
            currentKey = key;
            document.querySelectorAll('.svg-tab-btn').forEach(b => {
                b.classList.toggle('active', b.getAttribute('data-diagram') === key);
            });
            if (svgCache[key]) {
                container.innerHTML = svgCache[key];
                const svgRoot = container.querySelector('svg');
                if (svgRoot) bindEvents(svgRoot);
                return;
            }
            container.innerHTML = '<div style="padding:30px;text-align:center;color:#555;">Loading diagram...</div>';
            fetch(svgUrls[key])
                .then(r => r.text())
                .then(svgText => {
                    svgCache[key] = svgText;
                    if (currentKey === key) {
                        container.innerHTML = svgText;
                        const svgRoot = container.querySelector('svg');
                        if (svgRoot) bindEvents(svgRoot);
                    }
                })
                .catch(() => {
                    container.innerHTML = '<div style="padding:20px;color:#b00;">Failed to load SVG diagram.</div>';
                });
        }

        document.querySelectorAll('.svg-tab-btn').forEach(btn => {
            btn.addEventListener('click', () => loadDiagram(btn.getAttribute('data-diagram')));
        });

        updateSummaryList();
        loadDiagram(currentKey);
    };
})();
