"""Helper utilities for the 3 Head & Neck clickable SVG diagrams."""
import os
import xml.etree.ElementTree as ET
from django.conf import settings
from clinical.models import SVGRegion, ClinicalSVGFinding


SVG_SPECS = {
    'oral_cavity': {
        'label': 'Oral Cavity',
        'static_path': 'svg/oral_cavity.svg',
        'filename': 'oral_cavity.svg',
        'region_count': 52,
    },
    'oc_fom': {
        'label': 'Ventral Tongue & FOM',
        'static_path': 'svg/oc_fom.svg',
        'filename': 'oc_fom.svg',
        'region_count': 6,
    },
    'idl': {
        'label': 'IDL (Larynx & Hypopharynx)',
        'static_path': 'svg/idl.svg',
        'filename': 'idl.svg',
        'region_count': 38,
    },
}


def get_regions_metadata():
    """Returns dict keyed by RegionID for tooltips/JS lookup."""
    data = {}
    for r in SVGRegion.objects.filter(is_active=True):
        data[r.region_code] = {
            'id': r.svg_region_id,
            'code': r.region_code,
            'label': r.display_label,
            'side': r.side or '',
            'diagram': r.diagram_key,
        }
    return data


def carry_forward_encounter_data(target_encounter, source_encounter, username='system'):
    """
    Carries forward BOTH baseline/previous SVG markings AND Lesion rows
    into a new encounter (e.g. Baseline -> Post-NAST -> Pre-RT -> Follow-up).
    """
    if not source_encounter or not target_encounter:
        return 0, 0
    lesion_count = 0
    svg_count = 0

    if not target_encounter.lesions.filter(soft_deleted=False).exists():
        from clinical.models import ClinicalLesion
        src_lesions = list(source_encounter.lesions.filter(soft_deleted=False).order_by('lesion_number', 'lesion_id'))
        for sl in src_lesions:
            ClinicalLesion.objects.create(
                encounter=target_encounter,
                lesion_number=sl.lesion_number,
                site=sl.site,
                laterality=sl.laterality,
                size_ap_mm=sl.size_ap_mm,
                size_ll_mm=sl.size_ll_mm,
                size_thickness_mm=sl.size_thickness_mm,
                lesion_notes=sl.lesion_notes,
                carried_forward_from_id=sl.lesion_id,
            )
            lesion_count += 1
        if lesion_count > 0:
            target_encounter.number_of_lesions = lesion_count
            target_encounter.save(update_fields=['number_of_lesions'])

    if not target_encounter.svg_findings.filter(soft_deleted=False).exists():
        for sf in source_encounter.svg_findings.filter(soft_deleted=False).select_related('region'):
            ClinicalSVGFinding.objects.get_or_create(
                encounter=target_encounter,
                region=sf.region,
                defaults={
                    'involvement_type': sf.involvement_type,
                    'lesion_type': sf.lesion_type,
                    'region_notes': sf.region_notes,
                    'entered_by': username,
                    'soft_deleted': False,
                },
            )
            svg_count += 1

    target_encounter.autopopulated_from_clinical_id = source_encounter.clinical_id
    target_encounter.save(update_fields=['autopopulated_from_clinical_id'])
    return lesion_count, svg_count


def render_marked_svg_png_bytes(diagram_key, marked_codes, max_width=700):
    """
    Produces a PNG image buffer of the SVG diagram with marked regions highlighted in red,
    using Pillow compositing over the embedded raster base image when svglib cannot render
    inline base64 images cleanly. Falls back gracefully if needed.
    """
    import base64
    import io
    import re
    from PIL import Image, ImageDraw

    spec = SVG_SPECS.get(diagram_key)
    if not spec:
        return None
    svg_path = os.path.join(settings.BASE_DIR, 'static', 'svg', spec['filename'])
    if not os.path.exists(svg_path):
        return None

    tree = ET.parse(svg_path)
    root = tree.getroot()
    vb = root.attrib.get('viewBox', '0 0 1000 1000').split()
    vb_x, vb_y, vb_w, vb_h = [float(v) for v in vb[:4]] if len(vb) == 4 else (0, 0, 1000, 1000)

    # Extract embedded base64 raster image
    base_img = None
    for el in root.iter():
        if el.tag.endswith('image'):
            href = el.attrib.get('{http://www.w3.org/1999/xlink}href') or el.attrib.get('href') or ''
            if href.startswith('data:image/') and ',' in href:
                b64_data = href.split(',', 1)[1]
                raw = base64.b64decode(b64_data)
                base_img = Image.open(io.BytesIO(raw)).convert('RGBA')
                break

    scale = max_width / vb_w if vb_w > 0 else 1.0
    out_w = max(100, int(round(vb_w * scale)))
    out_h = max(100, int(round(vb_h * scale)))

    canvas = Image.new('RGBA', (out_w, out_h), (255, 255, 255, 255))
    if base_img is not None:
        base_resized = base_img.resize((out_w, out_h), Image.Resampling.LANCZOS)
        canvas.alpha_composite(base_resized)

    overlay = Image.new('RGBA', (out_w, out_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    marked_set = set(marked_codes or [])

    # Simple SVG path polygon sampler for highlighting marked regions in PDF
    def _sample_path(d_str):
        tokens = re.findall(r'[MLHVZmlhvzCcSs]|[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?', d_str)
        polys = []
        cur = []
        cx = cy = sx = sy = 0.0
        cmd = None
        i = 0

        def _is_num(t):
            try:
                float(t)
                return True
            except Exception:
                return False

        while i < len(tokens):
            t = tokens[i]
            if not _is_num(t):
                cmd = t
                i += 1
                if cmd in ('Z', 'z'):
                    if cur:
                        polys.append(cur)
                        cur = []
                    cx, cy = sx, sy
                continue
            if cmd in ('M', 'm'):
                x, y = float(tokens[i]), float(tokens[i + 1]); i += 2
                if cmd == 'm':
                    cx += x; cy += y
                else:
                    cx, cy = x, y
                if cur:
                    polys.append(cur)
                sx, sy = cx, cy
                cur = [((cx - vb_x) * scale, (cy - vb_y) * scale)]
                cmd = 'l' if cmd == 'm' else 'L'
            elif cmd in ('L', 'l'):
                x, y = float(tokens[i]), float(tokens[i + 1]); i += 2
                if cmd == 'l':
                    cx += x; cy += y
                else:
                    cx, cy = x, y
                cur.append(((cx - vb_x) * scale, (cy - vb_y) * scale))
            elif cmd in ('H', 'h'):
                x = float(tokens[i]); i += 1
                cx = cx + x if cmd == 'h' else x
                cur.append(((cx - vb_x) * scale, (cy - vb_y) * scale))
            elif cmd in ('V', 'v'):
                y = float(tokens[i]); i += 1
                cy = cy + y if cmd == 'v' else y
                cur.append(((cx - vb_x) * scale, (cy - vb_y) * scale))
            elif cmd in ('C', 'c') and i + 5 < len(tokens):
                x1, y1, x2, y2, x, y = [float(tokens[i + k]) for k in range(6)]; i += 6
                if cmd == 'c':
                    p1 = (cx + x1, cy + y1); p2 = (cx + x2, cy + y2); p3 = (cx + x, cy + y)
                else:
                    p1 = (x1, y1); p2 = (x2, y2); p3 = (x, y)
                p0 = (cx, cy)
                for step in range(1, 5):
                    tt = step / 4.0
                    mt = 1 - tt
                    px = mt**3 * p0[0] + 3 * mt**2 * tt * p1[0] + 3 * mt * tt**2 * p2[0] + tt**3 * p3[0]
                    py = mt**3 * p0[1] + 3 * mt**2 * tt * p1[1] + 3 * mt * tt**2 * p2[1] + tt**3 * p3[1]
                    cur.append(((px - vb_x) * scale, (py - vb_y) * scale))
                cx, cy = p3
            elif cmd in ('S', 's') and i + 3 < len(tokens):
                x2, y2, x, y = [float(tokens[i + k]) for k in range(4)]; i += 4
                cx = cx + x if cmd == 's' else x
                cy = cy + y if cmd == 's' else y
                cur.append(((cx - vb_x) * scale, (cy - vb_y) * scale))
            else:
                i += 1
        if cur:
            polys.append(cur)
        return polys

    for el in root.iter():
        eid = el.attrib.get('id')
        if eid and eid in marked_set and el.tag.endswith('path'):
            d_str = el.attrib.get('d', '')
            if d_str:
                try:
                    for poly in _sample_path(d_str):
                        if len(poly) >= 3:
                            draw.polygon(poly, fill=(255, 42, 42, 165), outline=(170, 0, 0, 230))
                except Exception:
                    pass

    canvas.alpha_composite(overlay)
    out = io.BytesIO()
    canvas.convert('RGB').save(out, format='PNG')
    out.seek(0)
    return out
