"""새 화면(Qt) 색·글꼴. 전선 색은 도면 레이어 색(core/drawing/settings.LAYERS)을 어두운 바탕에 맞춘 것"""
from pyqtgraph.Qt import QtGui

BACKGROUND, PANEL, BASE = '#15181d', '#22262d', '#1a1d23'
TEXT, DIM, ACCENT = '#dfe3ea', '#8b94a3', '#3b82f6'
SELECTED = '#ff5252'

LAYER_COLORS = {
    'rail': '#4b5563', 'bracket': '#c084fc', 'pole': '#22d3ee', 'contact': '#4ade80', 'messenger': '#2f9e5b',
    'inactive': '#f87171', 'feeder': '#facc15', 'protect': '#fb923c', 'flowstop': '#f472b6', 'other_wire': '#9ca3af',
    # 단면·3D 메시 종류 (PreviewCategory)
    'BEAM': '#7dd3fc', 'POLE': '#7dd3fc', 'BRACKET': '#c084fc', 'FEEDER': '#d6b25e', 'TRACK': '#6b7280',
    'STRUCTURE': '#475569', 'CENTERLINE': '#b45353',
}
TRACK_COLORS = ['#60a5fa', '#34d399', '#a78bfa', '#fbbf24', '#f472b6', '#2dd4bf']


def track_color(tracks, track):
    tracks = list(tracks)
    return TRACK_COLORS[(tracks.index(track) if track in tracks else 0) % len(TRACK_COLORS)]


def apply(app):
    app.setStyle('Fusion')
    p, role, color = QtGui.QPalette(), QtGui.QPalette.ColorRole, QtGui.QColor
    for r, c in ((role.Window, PANEL), (role.WindowText, TEXT), (role.Base, BASE), (role.AlternateBase, PANEL),
                 (role.Text, TEXT), (role.Button, PANEL), (role.ButtonText, TEXT), (role.ToolTipBase, PANEL),
                 (role.ToolTipText, TEXT), (role.Highlight, ACCENT), (role.HighlightedText, '#ffffff'),
                 (role.PlaceholderText, DIM)):
        p.setColor(r, color(c))
    for r in (role.Text, role.ButtonText, role.WindowText):
        p.setColor(QtGui.QPalette.ColorGroup.Disabled, r, color(DIM))
    app.setPalette(p)
