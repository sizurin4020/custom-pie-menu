# 拡張機能(ZIP)として入れた場合、bl_info は実行時に参照できない(NameErrorになる)。
# コードの中ではこの定数を使うこと。bl_info・blender_manifest.toml と同じ値にそろえる
ADDON_VERSION = (2, 1, 8)

bl_info = {
    "name": "Custom Pie Menu",
    "author": "szrn",
    "version": (2, 1, 8),
    "blender": (5, 0, 1),
    "location": "Anywhere > Q key / Edit > Preferences > Add-ons > Custom Pie Menu",
    "description": "押しづらいショートカットをパイメニューにまとめ、モードごとに内容を切り替えられます",
    "category": "Interface",
}

import ast
import json
import os
import re
import bpy
from bpy_extras.io_utils import ExportHelper, ImportHelper


# =====================================================================
# パイメニューの方向(0始まり: 0:左 1:右 2:下 3:上 4:左上 5:右上 6:左下 7:右下)
# =====================================================================
DIRECTION_LABELS = ["↑ 上", "↗ 右上", "→ 右", "↘ 右下", "↓ 下", "↙ 左下", "← 左", "↖ 左上"]
DIRECTION_ARROWS = ["↑", "↗", "→", "↘", "↓", "↙", "←", "↖"]
CALL_ORDER_INDICES = [6, 2, 4, 0, 7, 1, 5, 3]
# プリファレンス画面の3x3グリッド配置(真ん中は矢印表示用に空ける)
GRID_ORDER = [[7, 0, 1], [6, None, 2], [5, 4, 3]]
MAX_ITEMS_PER_PIE = 8

PIE_MODES = [
    ('OBJECT', "オブジェクトモード", ["Object Mode", "Object Non-modal"], 'VIEW_3D'),
    ('EDIT_MESH', "編集モード(メッシュ)", ["Mesh"], 'VIEW_3D'),
    ('EDIT_CURVE', "編集モード(カーブ)", ["Curve"], 'VIEW_3D'),
    ('EDIT_ARMATURE', "編集モード(アーマチュア)", ["Armature"], 'VIEW_3D'),
    ('POSE', "ポーズモード", ["Pose"], 'VIEW_3D'),
    ('SCULPT', "スカルプトモード", ["Sculpt"], 'VIEW_3D'),
    ('PAINT_WEIGHT', "ウェイトペイント", ["Weight Paint"], 'VIEW_3D'),
    ('PAINT_VERTEX', "頂点ペイント", ["Vertex Paint"], 'VIEW_3D'),
    ('PAINT_TEXTURE', "テクスチャペイント", ["Image Paint"], 'VIEW_3D'),
    ('UV_EDITOR', "UVエディター", ["UV Editor"], 'IMAGE_EDITOR'),
    ('IMAGE_EDITOR', "画像エディター", ["Image"], 'IMAGE_EDITOR'),
    ('NODE_GEOMETRY', "ジオメトリノード", ["Node Editor"], 'NODE_EDITOR'),
    ('NODE_SHADER', "シェーダーエディター", ["Node Editor"], 'NODE_EDITOR'),
    ('NODE_TEXTURE', "テクスチャノードエディター", ["Node Editor"], 'NODE_EDITOR'),
    ('NODE_COMPOSITOR', "コンポジター", ["Node Editor"], 'NODE_EDITOR'),
    ('DOPESHEET', "ドープシート", ["Dopesheet", "Dopesheet Generic"], 'DOPESHEET_EDITOR'),
    ('GRAPH_EDITOR', "グラフエディター", ["Graph Editor", "Graph Editor Generic"], 'GRAPH_EDITOR'),
]
COMMON_KEYMAPS_BY_AREA = {
    'VIEW_3D': ["3D View", "3D View Generic", "Screen", "Window", "Property Editor"],
    'IMAGE_EDITOR': ["Image Generic", "Screen", "Window"],
    'NODE_EDITOR': ["Node Generic", "Screen", "Window"],
    'DOPESHEET_EDITOR': ["Animation", "Animation Channels", "Screen", "Window"],
    'GRAPH_EDITOR': ["Animation", "Animation Channels", "Screen", "Window"],
}
COMMON_TARGET = 'COMMON'
PRESS_KEY_IDNAME = "pie_menu_prefs.press_key"
SHARED_TARGET = 'SHARED'
DISABLED_IDNAME = "pie_menu_prefs.disabled_slot"
# 共通メニューでキー検出するときに調べるキーマップ(どのエディターでも効くもの)
COMMON_SCAN_KEYMAPS = ["Window", "Screen", "Screen Editing", "Property Editor", "Outliner", "3D View Generic"]

# ノードエディターの area.ui_type → 疑似モード
NODE_TREE_MODE_IDS = {
    'GeometryNodeTree': 'NODE_GEOMETRY',
    'ShaderNodeTree': 'NODE_SHADER',
    'TextureNodeTree': 'NODE_TEXTURE',
    'CompositorNodeTree': 'NODE_COMPOSITOR',
}

EDIT_TARGET_ICONS = {
    SHARED_TARGET: 'KEY_RETURN',
    COMMON_TARGET: 'MENU_PANEL',
    'OBJECT': 'OBJECT_DATAMODE',
    'EDIT_MESH': 'EDITMODE_HLT',
    'EDIT_CURVE': 'CURVE_DATA',
    'EDIT_ARMATURE': 'ARMATURE_DATA',
    'POSE': 'POSE_HLT',
    'SCULPT': 'SCULPTMODE_HLT',
    'PAINT_WEIGHT': 'WPAINT_HLT',
    'PAINT_VERTEX': 'VPAINT_HLT',
    'PAINT_TEXTURE': 'TPAINT_HLT',
    'UV_EDITOR': 'UV',
    'IMAGE_EDITOR': 'IMAGE_DATA',
    'NODE_GEOMETRY': 'GEOMETRY_NODES',
    'NODE_SHADER': 'NODE_MATERIAL',
    'NODE_TEXTURE': 'NODE_TEXTURE',
    'NODE_COMPOSITOR': 'NODE_COMPOSITING',
    'DOPESHEET': 'ACTION',
    'GRAPH_EDITOR': 'GRAPH',
}
EDIT_TARGET_ITEMS = [
    (SHARED_TARGET, "キーボードメニュー(全モード共通)",
     "全モードのメニューに共通で乗る項目。専用メニューが空きの方向だけを埋める",
     EDIT_TARGET_ICONS[SHARED_TARGET], 0),
    (COMMON_TARGET, "サブメニュー(専用がない場所)",
     "専用設定のないモードや、ヘッダー・アウトライナー・サイドバー等で使われるメニュー",
     EDIT_TARGET_ICONS[COMMON_TARGET], 1)
] + [
    (mode_id, label, "", EDIT_TARGET_ICONS.get(mode_id, 'NONE'), i + 2)
    for i, (mode_id, label, _keymaps, _area) in enumerate(PIE_MODES)
]
SCAN_MODE_ITEMS = [(COMMON_TARGET, "サブメニュー(専用がない場所)", "")] + [
    (mode_id, label, "") for mode_id, label, _keymaps, _area in PIE_MODES
] + [
    ('ANY', "すべて", ""),
]


def direction_label(index):
    if index < len(DIRECTION_LABELS):
        return DIRECTION_LABELS[index]
    return f"({index + 1})"


def parse_props_string(props_str):
    props_str = (props_str or "").strip()
    if not props_str:
        return {}
    try:
        tree = ast.parse(f"f({props_str})", mode='eval')
        call = tree.body
        result = {}
        for kw in call.keywords:
            result[kw.arg] = ast.literal_eval(kw.value)
        return result
    except Exception:
        return {}


_EMPTY_SLOT = ("", "", "", "")
# まとめて循環させる項目に付けるアイコン
CYCLE_ICON = 'FILE_REFRESH'


# 初期設定。各リストは「↑上, ↗右上, →右, ↘右下, ↓下, ↙左下, ←左, ↖左上」の順(8枠)。
# 空欄の枠は _EMPTY_SLOT にする。
_PIVOT = "data_path='tool_settings.transform_pivot_point', value="
DEFAULT_MENUS = {
    COMMON_TARGET: [
        ("FBXをエクスポート", "", "export_scene.fbx",
         "object_types={'LIGHT', 'ARMATURE', 'CAMERA', 'MESH', 'OTHER', 'EMPTY'}"),
        _EMPTY_SLOT,
        _EMPTY_SLOT,
        ("Toggle Language", "", "toggle_language.toggle_language", ""),
        ("Import FBX", "", "wm.fbx_import", "sort_method='DEFAULT'"),
        _EMPTY_SLOT,
        ("プリファレンスを開く", "", "screen.userpref_show", ""),
        _EMPTY_SLOT,
    ],
    'OBJECT': [
        ("中点", 'PIVOT_MEDIAN', "wm.context_set_enum", _PIVOT + "'MEDIAN_POINT'"),
        ("原点をジオメトリへ移動", "", "object.origin_set", "type='ORIGIN_GEOMETRY'"),
        ("Toggle Orbit Method", "", "view3d.toggle_orbit_method", ""),
        ("ローカル表示", 'VIEW_ZOOM', "view3d.localview", ""),
        ("それぞれの原点", 'PIVOT_INDIVIDUAL', "wm.context_set_enum", _PIVOT + "'INDIVIDUAL_ORIGINS'"),
        ("AutoMirror", "", "object.automirror", ""),
        ("Shade Smooth / Shade Auto Smooth / Shade Flat", CYCLE_ICON, "pie_menu_prefs.cycle_items",
         "steps=[('Shade Smooth', '', 'object.shade_smooth', ''), "
         "('Shade Auto Smooth', '', 'object.shade_auto_smooth', ''), "
         "('Shade Flat', '', 'object.shade_flat', '')]"),
        ("アクティブ要素", 'PIVOT_ACTIVE', "wm.context_set_enum", _PIVOT + "'ACTIVE_ELEMENT'"),
    ],
    'EDIT_MESH': [
        ("中点", 'PIVOT_MEDIAN', "wm.context_set_enum", _PIVOT + "'MEDIAN_POINT'"),
        ("結合", 'EDGESEL', "mesh.vert_connect_path", ""),
        ("直前のパラメーターを表示", "", "screen.redo_last", ""),
        ("ローカル表示", 'VIEW_ZOOM', "view3d.localview", ""),
        ("それぞれの原点", 'PIVOT_INDIVIDUAL', "wm.context_set_enum", _PIVOT + "'INDIVIDUAL_ORIGINS'"),
        ("頂点をスムーズに", 'MOD_SMOOTH', "mesh.vertices_smooth", ""),
        ("マージ", 'AUTOMERGE_ON', "wm.call_menu", "name='VIEW3D_MT_edit_mesh_merge'"),
        ("アクティブ要素", 'PIVOT_ACTIVE', "wm.context_set_enum", _PIVOT + "'ACTIVE_ELEMENT'"),
    ],
}


def default_pie_items(target=COMMON_TARGET):
    """初期設定を返す。専用の初期設定が無いモードは None"""
    return DEFAULT_MENUS.get(target)


class PIE_MenuItem(bpy.types.PropertyGroup):
    label: bpy.props.StringProperty(name="表示名", default="新しい項目")
    icon: bpy.props.StringProperty(name="アイコン", default="")
    idname: bpy.props.StringProperty(name="オペレーターID", default="")
    props: bpy.props.StringProperty(name="追加設定", default="")
    # まとめた項目を順番に入れ替えるための現在位置(0始まり)
    cycle_index: bpy.props.IntProperty(name="現在の順番", default=0)


class PIE_ModeMenu(bpy.types.PropertyGroup):
    mode_id: bpy.props.StringProperty()
    entries: bpy.props.CollectionProperty(type=PIE_MenuItem)


class PIE_KeyLookupResult(bpy.types.PropertyGroup):
    keymap_name: bpy.props.StringProperty()
    idname: bpy.props.StringProperty()
    label: bpy.props.StringProperty()
    icon: bpy.props.StringProperty(default="")
    props: bpy.props.StringProperty(default="")


def get_mode_menu(prefs, mode_id, create=False):
    for menu in prefs.mode_menus:
        if menu.mode_id == mode_id:
            return menu
    if create:
        menu = prefs.mode_menus.add()
        menu.mode_id = mode_id
        return menu
    return None


def ensure_mode_menus(prefs):
    """足りないモードの枠を作る。新しく作ったモードに初期設定があれば、それを入れる。
    (すでにある枠には触らない。ユーザーが空にしたものを勝手に埋め直さないため)
    """
    existing = {menu.mode_id for menu in prefs.mode_menus}
    for mode_id, _label, _keymaps, _area in PIE_MODES:
        if mode_id not in existing:
            menu = get_mode_menu(prefs, mode_id, create=True)
            if default_pie_items(mode_id):
                fill_default_items(menu.entries, mode_id)


def get_edit_owner(prefs, create=False):
    if prefs.edit_target == COMMON_TARGET:
        return prefs, "pie_items"
    if prefs.edit_target == SHARED_TARGET:
        return prefs, "shared_items"
    menu = get_mode_menu(prefs, prefs.edit_target, create=create)
    if menu is None:
        return None, ""
    return menu, "entries"


def get_edit_items(prefs, create=False):
    owner, prop_name = get_edit_owner(prefs, create=create)
    if owner is None:
        return None
    items = getattr(owner, prop_name)
    ensure_full_slots(items)
    return items


def get_active_item(prefs):
    items = get_edit_items(prefs)
    if items is not None and 0 <= prefs.active_index < len(items):
        return items[prefs.active_index]
    return None


def edit_target_label(prefs):
    for ident, name, *_rest in EDIT_TARGET_ITEMS:
        if ident == prefs.edit_target:
            return name
    return prefs.edit_target


def resolve_active_mode_id(context, ignore_region=False):
    """カーソル位置から、使うメニューの識別子を決める。
    ・エディター本体(メイン領域)の上 → そのエディター/モード専用メニュー
    ・ヘッダー/サイドバー/ツールバー/アウトライナー等、専用メニューが無い場所 → 共通メニュー
    """
    area = getattr(context, "area", None)
    if area is None:
        return COMMON_TARGET

    # ヘッダー・サイドバー・ツールバー・ナビゲーションバー等(メイン領域以外)は共通
    region = getattr(context, "region", None)
    if not ignore_region and region is not None and region.type != 'WINDOW':
        return COMMON_TARGET

    if area.type == 'VIEW_3D':
        return getattr(context, "mode", COMMON_TARGET)

    if area.type == 'IMAGE_EDITOR':
        ui_type = getattr(area, "ui_type", None)
        if ui_type == 'UV':
            return 'UV_EDITOR'
        if ui_type is not None:
            return 'IMAGE_EDITOR'
        space = context.space_data
        sub_mode = getattr(space, "ui_mode", None) or getattr(space, "mode", None)
        if sub_mode == 'UV':
            return 'UV_EDITOR'
        return 'IMAGE_EDITOR'

    if area.type == 'NODE_EDITOR':
        tree_type = getattr(area, "ui_type", None)
        if tree_type is None:
            tree_type = getattr(context.space_data, "tree_type", None)
        # 上に無い種類のノードツリーは共通メニューになる
        return NODE_TREE_MODE_IDS.get(tree_type, COMMON_TARGET)

    if area.type == 'DOPESHEET_EDITOR':
        # タイムライン表示のときは共通メニュー
        if getattr(area, "ui_type", None) == 'TIMELINE':
            return COMMON_TARGET
        return 'DOPESHEET'

    if area.type == 'GRAPH_EDITOR':
        return 'GRAPH_EDITOR'

    # アウトライナー・プロパティ等
    return COMMON_TARGET


def resolve_pie_items(prefs, mode_id):
    menu = get_mode_menu(prefs, mode_id)
    if menu is not None and len(menu.entries) > 0:
        base = list(menu.entries)
    else:
        base = list(prefs.pie_items)
    # 共通メニュー(全モード共通)は、専用/サブが空きの方向だけを埋める
    shared = list(getattr(prefs, "shared_items", []))
    merged = []
    for i in range(8):
        item = base[i] if i < len(base) else None
        if item is not None and item.idname == DISABLED_IDNAME:
            item = None
        elif (item is None or not item.idname) and i < len(shared) and shared[i].idname:
            item = shared[i]
        merged.append(item)
    return merged


def fill_default_items(items, target=COMMON_TARGET):
    items.clear()
    for label, icon, idname, props in (default_pie_items(target) or []):
        item = items.add()
        item.label = label
        item.icon = icon
        item.idname = idname
        item.props = props
        item.cycle_index = 0


def copy_items(src_items, dst_items):
    dst_items.clear()
    for s in src_items:
        d = dst_items.add()
        d.label = s.label
        d.icon = s.icon
        d.idname = s.idname
        d.props = s.props
        d.cycle_index = s.cycle_index


def ensure_full_slots(items):
    if 0 < len(items) < MAX_ITEMS_PER_PIE:
        while len(items) < MAX_ITEMS_PER_PIE:
            clear_item_fields(items.add())


def find_empty_slot(items):
    for i, item in enumerate(items):
        if not item.idname or item.idname == DISABLED_IDNAME:
            return i
    return None


def clear_item_fields(item):
    item.label = ""
    item.icon = ""
    item.idname = ""
    item.props = ""
    item.cycle_index = 0


def resolve_modifier_type_info(mod_type_str):
    if not mod_type_str:
        return None, ""
    try:
        enum_items = bpy.types.OBJECT_OT_modifier_add.bl_rna.properties["type"].enum_items
        item = enum_items.get(mod_type_str)
        if item is not None:
            icon = item.icon if item.icon and item.icon != 'NONE' else f"MOD_{mod_type_str}"
            return item.name, icon
    except Exception:
        pass
    return None, f"MOD_{mod_type_str}"


def extract_node_group_asset_label(relative_id):
    if not relative_id:
        return None
    base = os.path.basename(str(relative_id).replace("\\", "/"))
    return base if base else None


# =====================================================================
# UIリスト・項目操作オペレーター
# =====================================================================
class PIE_UL_items(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.label(text=direction_label(index))
        row.label(text=item.label if item.label else "(未設定)")
        row.label(text=item.idname if item.idname else "(未設定)")


def _slot_grid_pos(index):
    """方向インデックス → 3x3グリッドの (列, 行)。真ん中は (1, 1)"""
    for row_i, grid_row in enumerate(GRID_ORDER):
        for col_i, slot_index in enumerate(grid_row):
            if slot_index == index:
                return col_i, row_i
    return 1, 1


def _swap_items(items, index_a, index_b):
    a, b = items[index_a], items[index_b]
    for attr in ("label", "icon", "idname", "props", "cycle_index"):
        value_a, value_b = getattr(a, attr), getattr(b, attr)
        setattr(a, attr, value_b)
        setattr(b, attr, value_a)


def _redraw_preferences(context):
    """プリファレンス画面を即座に再描画する。
    キー操作だけだとマウスを動かすまで画面が更新されず、
    ラグのように感じるため、編集操作の直後に必ず呼ぶ"""
    try:
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == 'PREFERENCES':
                    area.tag_redraw()
                    for region in area.regions:
                        region.tag_redraw()
    except Exception:
        pass
    if getattr(context, "area", None) is not None:
        context.area.tag_redraw()
        for region in context.area.regions:
            region.tag_redraw()


# 項目編集のアンドゥ用スナップショット(直近20回分)。
# Blender標準のアンドゥはプリファレンスの変更を戻せないため自前で持つ
_edit_undo_stack = []


def _push_edit_undo(prefs):
    """編集メニューの現在状態をアンドゥ用に保存する(変更前に呼ぶ)"""
    items = get_edit_items(prefs)
    snapshot = {
        "edit_target": prefs.edit_target,
        "active_index": prefs.active_index,
        "items": None if items is None or len(items) == 0 else [
            {attr: getattr(item, attr)
             for attr in ("label", "icon", "idname", "props", "cycle_index")}
            for item in items
        ],
    }
    _edit_undo_stack.append(snapshot)
    del _edit_undo_stack[:-20]


class PIE_OT_undo_edit(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.undo_edit"
    bl_label = "項目編集をアンドゥ"
    bl_description = "直前の項目編集(削除・貼り付け・移動など)を元に戻します(Ctrl+Z)"

    @classmethod
    def poll(cls, context):
        area = getattr(context, "area", None)
        if area is None or area.type != 'PREFERENCES':
            return False
        if context.preferences.active_section != 'ADDONS':
            return False
        return bool(_edit_undo_stack)

    def execute(self, context):
        if not _edit_undo_stack:
            return {'CANCELLED'}
        snapshot = _edit_undo_stack.pop()
        prefs = context.preferences.addons[__name__].preferences
        if prefs.edit_target != snapshot["edit_target"]:
            prefs.edit_target = snapshot["edit_target"]
        items = get_edit_items(prefs, create=True)
        if items is None:
            return {'CANCELLED'}
        if snapshot["items"] is None:
            items.clear()
        else:
            items.clear()
            for data in snapshot["items"]:
                item = items.add()
                for attr, value in data.items():
                    setattr(item, attr, value)
        prefs.active_index = snapshot["active_index"]
        save_backup(prefs)
        self.report({'INFO'}, "項目編集を元に戻しました")
        _redraw_preferences(context)
        return {'FINISHED'}


class PIE_OT_select_slot(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.select_slot"
    bl_label = "方向を選択"
    bl_description = "この方向のマスを選択します(もう一度押すと選択解除)"

    index: bpy.props.IntProperty(default=-1)

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        # 選択中のマスをもう一度押したら選択解除(真ん中が●に戻る)
        prefs.active_index = -1 if prefs.active_index == self.index else self.index
        _redraw_preferences(context)
        return {'FINISHED'}

    def invoke(self, context, event):
        self.execute(context)
        prefs = context.preferences.addons[__name__].preferences
        if prefs.active_index < 0:
            _redraw_preferences(context)
            return {'FINISHED'}
        # マスにカーソルが乗ったままだと、Ctrl+Cはボタン側のコピーに
        # 先に取られてしまう。そのため選択直後だけモーダルでキーを受け、
        # 次のクリックで終了する(クリック自体は下のボタンへ通す)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        area = getattr(context, "area", None)
        if area is None or area.type != 'PREFERENCES':
            _redraw_preferences(context)
            return {'FINISHED'}
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            return {'FINISHED', 'PASS_THROUGH'}
        if event.value == 'PRESS':
            if event.ctrl and event.type == 'C':
                try:
                    bpy.ops.pie_menu_prefs.item_copy()
                except RuntimeError:
                    pass
                _redraw_preferences(context)
                return {'FINISHED'}
            if event.ctrl and event.type == 'X':
                try:
                    bpy.ops.pie_menu_prefs.item_cut()
                except RuntimeError:
                    pass
                _redraw_preferences(context)
                return {'FINISHED'}
            if event.ctrl and event.type == 'V':
                try:
                    bpy.ops.pie_menu_prefs.item_paste()
                except RuntimeError:
                    pass
                _redraw_preferences(context)
                return {'FINISHED'}
            if event.ctrl and event.type == 'Z':
                try:
                    bpy.ops.pie_menu_prefs.undo_edit()
                except RuntimeError:
                    pass
                _redraw_preferences(context)
                return {'FINISHED'}
            if event.type in {'BACK_SPACE', 'DEL'}:
                try:
                    bpy.ops.pie_menu_prefs.item_remove()
                except RuntimeError:
                    pass
                _redraw_preferences(context)
                return {'FINISHED'}
        return {'PASS_THROUGH'}


class PIE_OT_item_copy(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.item_copy"
    bl_label = "項目をコピー"
    bl_description = ("選択中の項目をコピーします(Ctrl+Cでも可)。編集するメニューを"
                      "切り替えて「貼り付け」を押すと、別のメニューにも同じ項目を置けます")

    @classmethod
    def poll(cls, context):
        # プリファレンスのアドオン画面で、項目のマスが選択されているときだけ
        # Ctrl+Cを拾う(それ以外では通常のコピーに任せる)
        area = getattr(context, "area", None)
        if area is None or area.type != 'PREFERENCES':
            return False
        if context.preferences.active_section != 'ADDONS':
            return False
        prefs = context.preferences.addons[__name__].preferences
        items = get_edit_items(prefs)
        idx = prefs.active_index
        return items is not None and 0 <= idx < len(items) and bool(items[idx].idname)

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        items = get_edit_items(prefs)
        idx = prefs.active_index
        if items is None or not (0 <= idx < len(items)) or not items[idx].idname:
            self.report({'WARNING'}, "コピーする項目のマスを選んでください")
            return {'CANCELLED'}
        item = items[idx]
        prefs.clipboard_item = json.dumps({
            "label": item.label, "icon": item.icon, "idname": item.idname,
            "props": item.props, "cycle_index": item.cycle_index,
            "from_menu": edit_target_label(prefs),
            "from_direction": direction_label(idx),
        }, ensure_ascii=False)
        self.report({'INFO'}, f"「{item.label}」をコピーしました")
        _redraw_preferences(context)
        return {'FINISHED'}



class PIE_OT_item_cut(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.item_cut"
    bl_label = "項目を切り取り"
    bl_description = "選択中の項目をコピーして削除します(Ctrl+Xでも可)。Ctrl+Vで別の場所へ貼れます"

    @classmethod
    def poll(cls, context):
        area = getattr(context, "area", None)
        if area is None or area.type != 'PREFERENCES':
            return False
        if context.preferences.active_section != 'ADDONS':
            return False
        prefs = context.preferences.addons[__name__].preferences
        items = get_edit_items(prefs)
        idx = prefs.active_index
        return items is not None and 0 <= idx < len(items) and bool(items[idx].idname)

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        items = get_edit_items(prefs)
        idx = prefs.active_index
        if items is None or not (0 <= idx < len(items)) or not items[idx].idname:
            self.report({'WARNING'}, "切り取る項目のマスを選んでください")
            return {'CANCELLED'}
        item = items[idx]
        label = item.label
        prefs.clipboard_item = json.dumps({
            "label": item.label, "icon": item.icon, "idname": item.idname,
            "props": item.props, "cycle_index": item.cycle_index,
            "from_menu": edit_target_label(prefs),
            "from_direction": direction_label(idx),
        }, ensure_ascii=False)
        _push_edit_undo(prefs)
        clear_item_fields(item)
        save_backup(prefs)
        self.report({'INFO'}, f"「{label}」を切り取りました(Ctrl+Vで貼れます)")
        _redraw_preferences(context)
        return {'FINISHED'}


class PIE_OT_item_paste(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.item_paste"
    bl_label = "項目を貼り付け"
    bl_description = ("コピーした項目を選択中のマスに貼り付けます(Ctrl+Vでも可。"
                      "未選択なら最初の空きマスへ)")

    @classmethod
    def poll(cls, context):
        area = getattr(context, "area", None)
        if area is None or area.type != 'PREFERENCES':
            return False
        if context.preferences.active_section != 'ADDONS':
            return False
        prefs = context.preferences.addons[__name__].preferences
        return bool(prefs.clipboard_item)

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        try:
            data = json.loads(prefs.clipboard_item) if prefs.clipboard_item else None
        except Exception:
            data = None
        if not data or not data.get("idname"):
            self.report({'WARNING'}, "先に項目をコピーしてください")
            return {'CANCELLED'}
        _push_edit_undo(prefs)
        items = get_edit_items(prefs, create=True)
        if items is None:
            return {'CANCELLED'}
        if len(items) == 0:
            # 専用設定が無いメニューへ貼る場合は、専用設定を新規に作る
            for _ in range(MAX_ITEMS_PER_PIE):
                clear_item_fields(items.add())
        if 0 <= prefs.active_index < len(items):
            idx = prefs.active_index
        else:
            idx = find_empty_slot(items)
            if idx is None:
                self.report({'WARNING'}, "空きマスがありません。貼る場所のマスを選んでください")
                return {'CANCELLED'}
        item = items[idx]
        item.label = data.get("label", "")
        item.icon = data.get("icon", "")
        item.idname = data.get("idname", "")
        item.props = data.get("props", "")
        item.cycle_index = int(data.get("cycle_index", 0))
        prefs.active_index = idx
        save_backup(prefs)
        self.report({'INFO'},
                    f"「{item.label}」を{edit_target_label(prefs)}の"
                    f"{direction_label(idx)}に貼り付けました")
        _redraw_preferences(context)
        return {'FINISHED'}


def _drag_geometry(region_w, region_h, ui_scale):
    """ドラッグ並べ替えオーバーレイの配置(領域ピクセル座標、原点は左下)"""
    s = max(0.5, ui_scale)
    grid_w = min(region_w - 32 * s, 680 * s)
    cell_w = grid_w / 3.0
    cell_h = 56 * s
    title_h = 36 * s
    pad = 16 * s
    panel_w = grid_w + pad * 2
    panel_h = cell_h * 3 + title_h + pad * 2
    panel_x = (region_w - panel_w) / 2.0
    panel_y = (region_h - panel_h) / 2.0
    return {
        "s": s, "cell_w": cell_w, "cell_h": cell_h, "title_h": title_h,
        "pad": pad, "panel_x": panel_x, "panel_y": panel_y,
        "panel_w": panel_w, "panel_h": panel_h,
        "grid_x": panel_x + pad,
        "grid_top": panel_y + panel_h - title_h - pad,
    }


def _drag_cell_rect(geo, col, row):
    x0 = geo["grid_x"] + col * geo["cell_w"]
    y1 = geo["grid_top"] - row * geo["cell_h"]
    return x0, y1 - geo["cell_h"], x0 + geo["cell_w"], y1


def _drag_slot_at(geo, mouse_x, mouse_y):
    col = int((mouse_x - geo["grid_x"]) // geo["cell_w"])
    row = int((geo["grid_top"] - mouse_y) // geo["cell_h"])
    if 0 <= col < 3 and 0 <= row < 3:
        return GRID_ORDER[row][col], col, row
    return None, col, row


def _draw_rect(x0, y0, x1, y1, color):
    import gpu
    from gpu_extras.batch import batch_for_shader
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    batch = batch_for_shader(shader, 'TRI_FAN',
                             {"pos": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]})
    shader.bind()
    shader.uniform_float("color", color)
    batch.draw(shader)


def _draw_rect_border(x0, y0, x1, y1, color, width=2.0):
    import gpu
    from gpu_extras.batch import batch_for_shader
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    batch = batch_for_shader(shader, 'LINE_LOOP',
                             {"pos": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]})
    gpu.state.line_width_set(width)
    shader.bind()
    shader.uniform_float("color", color)
    batch.draw(shader)
    gpu.state.line_width_set(1.0)


def _draw_centered_text(text, cx, cy, size, color, max_w):
    import blf
    font_id = 0
    blf.size(font_id, size)
    while text and blf.dimensions(font_id, text)[0] > max_w:
        text = text[:-2] + "…" if len(text) > 2 else ""
    if not text:
        return
    w, h = blf.dimensions(font_id, text)
    blf.color(font_id, *color)
    blf.position(font_id, cx - w / 2.0, cy - h / 2.0, 0)
    blf.draw(font_id, text)


def _draw_drag_overlay(op):
    import gpu
    context = bpy.context
    region = context.region
    if region is None or region.type != 'WINDOW':
        return
    prefs = context.preferences.addons[__name__].preferences
    items = get_edit_items(prefs)
    if items is None or len(items) == 0:
        return
    geo = _drag_geometry(region.width, region.height,
                         context.preferences.view.ui_scale)
    s = geo["s"]
    gpu.state.blend_set('ALPHA')
    _draw_rect(0, 0, region.width, region.height, (0.0, 0.0, 0.0, 0.55))
    _draw_rect(geo["panel_x"], geo["panel_y"],
               geo["panel_x"] + geo["panel_w"], geo["panel_y"] + geo["panel_h"],
               (0.16, 0.16, 0.16, 0.98))
    _draw_centered_text(
        f"{edit_target_label(prefs)}: ボタンを掴んでドラッグで入れ替え"
        "(Esc / 右クリックで閉じる)",
        geo["panel_x"] + geo["panel_w"] / 2.0,
        geo["panel_y"] + geo["panel_h"] - geo["title_h"] / 2.0 - geo["pad"] / 2.0,
        14 * s, (0.9, 0.9, 0.9, 1.0), geo["panel_w"] - 16 * s)

    hover_slot = op._hover_slot
    drag_slot = op._drag_slot
    for row_i, grid_row in enumerate(GRID_ORDER):
        for col_i, slot_index in enumerate(grid_row):
            x0, y0, x1, y1 = _drag_cell_rect(geo, col_i, row_i)
            gap = 2 * s
            if slot_index is None:
                _draw_rect(x0 + gap, y0 + gap, x1 - gap, y1 - gap,
                           (0.10, 0.10, 0.10, 1.0))
                target = hover_slot if hover_slot is not None else drag_slot
                center_text = (DIRECTION_ARROWS[target]
                               if target is not None else "●")
                _draw_centered_text(center_text, (x0 + x1) / 2.0, (y0 + y1) / 2.0,
                                    20 * s, (0.85, 0.85, 0.85, 1.0), geo["cell_w"])
                continue
            item = items[slot_index] if slot_index < len(items) else None
            is_empty = item is None or not item.label
            if slot_index == drag_slot:
                color = (0.20, 0.20, 0.20, 1.0)
            elif drag_slot is not None and slot_index == hover_slot:
                color = (0.25, 0.42, 0.75, 1.0)
            elif is_empty:
                color = (0.23, 0.23, 0.23, 1.0)
            else:
                color = (0.33, 0.33, 0.33, 1.0)
            _draw_rect(x0 + gap, y0 + gap, x1 - gap, y1 - gap, color)
            if slot_index == hover_slot and drag_slot is None:
                _draw_rect_border(x0 + gap, y0 + gap, x1 - gap, y1 - gap,
                                  (0.45, 0.65, 1.0, 1.0), 2.0 * s)
            text = "ーーー" if is_empty else item.label
            if is_empty and prefs.edit_target != SHARED_TARGET:
                shared = prefs.shared_items
                if slot_index < len(shared) and shared[slot_index].idname:
                    s_item = shared[slot_index]
                    text = s_item.label or s_item.idname
                    if s_item.idname == PRESS_KEY_IDNAME:
                        text = "⌨ " + text
            text_color = ((0.55, 0.55, 0.55, 1.0) if is_empty or slot_index == drag_slot
                          else (0.92, 0.92, 0.92, 1.0))
            _draw_centered_text(text, (x0 + x1) / 2.0, (y0 + y1) / 2.0,
                                14 * s, text_color, geo["cell_w"] - 16 * s)

    if drag_slot is not None and op._mouse is not None:
        # 掴んだボタンがカーソルについてくる(脱着式ボタン)
        item = items[drag_slot]
        text = item.label or "ーーー"
        gw, gh = geo["cell_w"] - 4 * s, geo["cell_h"] - 4 * s
        gx = op._mouse[0] - op._grab_offset[0]
        gy = op._mouse[1] - op._grab_offset[1]
        _draw_rect(gx + 3 * s, gy - 3 * s, gx + gw + 3 * s, gy + gh - 3 * s,
                   (0.0, 0.0, 0.0, 0.45))
        _draw_rect(gx, gy, gx + gw, gy + gh, (0.30, 0.50, 0.90, 0.95))
        _draw_centered_text(text, gx + gw / 2.0, gy + gh / 2.0,
                            14 * s, (1.0, 1.0, 1.0, 1.0), gw - 16 * s)
    gpu.state.blend_set('NONE')


class PIE_OT_drag_arrange(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.drag_arrange"
    bl_label = "ドラッグで並べ替え"
    bl_description = ("3x3グリッドを大きく表示して、ボタンを掴んでドラッグで"
                      "位置を入れ替えられます(Esc / 右クリックで閉じる)")

    def invoke(self, context, event):
        prefs = context.preferences.addons[__name__].preferences
        items = get_edit_items(prefs)
        if items is None or len(items) == 0:
            self.report({'WARNING'},
                        "このメニューは専用設定がありません。"
                        "先にサブメニューをコピーするか項目を貼り付けてください")
            return {'CANCELLED'}
        self._hover_slot = None
        self._drag_slot = None
        self._mouse = None
        self._grab_offset = (0.0, 0.0)
        self._handle = bpy.types.SpacePreferences.draw_handler_add(
            _draw_drag_overlay, (self,), 'WINDOW', 'POST_PIXEL')
        context.window_manager.modal_handler_add(self)
        if context.area is not None:
            context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def _finish(self, context):
        if getattr(self, "_handle", None) is not None:
            bpy.types.SpacePreferences.draw_handler_remove(self._handle, 'WINDOW')
            self._handle = None
        if context.area is not None:
            context.area.tag_redraw()

    def modal(self, context, event):
        region = context.region
        if region is None:
            self._finish(context)
            return {'CANCELLED'}
        geo = _drag_geometry(region.width, region.height,
                             context.preferences.view.ui_scale)
        mouse_x, mouse_y = event.mouse_region_x, event.mouse_region_y
        slot, _col, _row = _drag_slot_at(geo, mouse_x, mouse_y)
        self._mouse = (mouse_x, mouse_y)
        self._hover_slot = slot

        if event.type == 'MOUSEMOVE':
            if context.area is not None:
                context.area.tag_redraw()
            return {'RUNNING_MODAL'}

        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            self._finish(context)
            return {'CANCELLED'}

        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            inside_panel = (
                geo["panel_x"] <= mouse_x <= geo["panel_x"] + geo["panel_w"]
                and geo["panel_y"] <= mouse_y <= geo["panel_y"] + geo["panel_h"])
            if not inside_panel:
                self._finish(context)
                return {'CANCELLED'}
            if slot is not None:
                col, row = _slot_grid_pos(slot)
                x0, y0, _x1, _y1 = _drag_cell_rect(geo, col, row)
                self._drag_slot = slot
                self._grab_offset = (mouse_x - x0, mouse_y - y0)
            if context.area is not None:
                context.area.tag_redraw()
            return {'RUNNING_MODAL'}

        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            if self._drag_slot is not None and slot is not None \
                    and slot != self._drag_slot:
                prefs = context.preferences.addons[__name__].preferences
                items = get_edit_items(prefs, create=True)
                if items is not None and len(items) >= MAX_ITEMS_PER_PIE:
                    _push_edit_undo(prefs)
                    _swap_items(items, self._drag_slot, slot)
                    prefs.active_index = slot
                    save_backup(prefs)
                    self.report({'INFO'},
                                f"{direction_label(self._drag_slot)}と"
                                f"{direction_label(slot)}を入れ替えました")
                    _redraw_preferences(context)
            self._drag_slot = None
            if context.area is not None:
                context.area.tag_redraw()
            return {'RUNNING_MODAL'}

        return {'RUNNING_MODAL'}


class PIE_OT_item_add(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.item_add"
    bl_label = "項目を追加"

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        items = get_edit_items(prefs, create=True)
        if items is None:
            return {'CANCELLED'}
        if len(items) == 0:
            for _ in range(MAX_ITEMS_PER_PIE):
                items.add()
        # 選択中の方向が空いていればそこへ、そうでなければ最初の空きへ入れる
        if 0 <= prefs.active_index < len(items) and (not items[prefs.active_index].idname
             or items[prefs.active_index].idname == DISABLED_IDNAME):
            idx = prefs.active_index
        else:
            idx = find_empty_slot(items)
        if idx is None:
            self.report({'WARNING'}, "8方向すべて使用中です。空ける方向を選んで削除してから追加してください")
            return {'CANCELLED'}
        _push_edit_undo(prefs)
        items[idx].label = "新しい項目"
        items[idx].cycle_index = 0
        prefs.active_index = idx
        _redraw_preferences(context)
        return {'FINISHED'}


class PIE_OT_item_remove(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.item_remove"
    bl_label = "項目を削除"
    bl_description = "選択中の項目を削除します(Backspace / Deleteキーでも可)"

    @classmethod
    def poll(cls, context):
        # プリファレンスのアドオン画面で、項目のあるマスが選択されている
        # ときだけBackspace/Deleteを拾う(テキスト入力中は入力欄に任せる)
        area = getattr(context, "area", None)
        if area is None or area.type != 'PREFERENCES':
            return False
        if context.preferences.active_section != 'ADDONS':
            return False
        prefs = context.preferences.addons[__name__].preferences
        items = get_edit_items(prefs)
        idx = prefs.active_index
        return items is not None and 0 <= idx < len(items) and bool(items[idx].idname)

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        items = get_edit_items(prefs)
        if items is None:
            return {'CANCELLED'}
        idx = prefs.active_index
        if 0 <= idx < len(items) and items[idx].idname:
            _push_edit_undo(prefs)
            label = items[idx].label
            clear_item_fields(items[idx])
            save_backup(prefs)
            self.report({'INFO'}, f"「{label}」を削除しました(Ctrl+Zで戻せます)")
        _redraw_preferences(context)
        return {'FINISHED'}


class PIE_OT_item_move(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.item_move"
    bl_label = "項目を移動"

    direction: bpy.props.EnumProperty(items=[('UP', "Up", ""), ('DOWN', "Down", "")])

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        items = get_edit_items(prefs)
        if items is None:
            return {'CANCELLED'}
        idx = prefs.active_index
        new_idx = idx - 1 if self.direction == 'UP' else idx + 1
        if 0 <= idx < len(items) and 0 <= new_idx < len(items):
            _push_edit_undo(prefs)
            a, b = items[idx], items[new_idx]
            a.label, b.label = b.label, a.label
            a.icon, b.icon = b.icon, a.icon
            a.idname, b.idname = b.idname, a.idname
            a.props, b.props = b.props, a.props
            a.cycle_index, b.cycle_index = b.cycle_index, a.cycle_index
            prefs.active_index = new_idx
        _redraw_preferences(context)
        return {'FINISHED'}


class PIE_OT_reset_defaults(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.reset_defaults"
    bl_label = "デフォルトに戻す"

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        _push_edit_undo(prefs)
        if prefs.edit_target == COMMON_TARGET:
            fill_default_items(prefs.pie_items)
        elif prefs.edit_target == SHARED_TARGET:
            prefs.shared_items.clear()
        else:
            menu = get_mode_menu(prefs, prefs.edit_target)
            if menu is not None:
                if default_pie_items(prefs.edit_target):
                    fill_default_items(menu.entries, prefs.edit_target)
                else:
                    menu.entries.clear()
        prefs.active_index = -1
        _redraw_preferences(context)
        return {'FINISHED'}


class PIE_OT_copy_from_common(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.copy_from_common"
    bl_label = "サブメニューをコピー"

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        if prefs.edit_target in (COMMON_TARGET, SHARED_TARGET):
            return {'CANCELLED'}
        menu = get_mode_menu(prefs, prefs.edit_target, create=True)
        if len(menu.entries) > 0:
            self.report({'WARNING'}, "すでに専用設定があるためコピーしませんでした")
            return {'CANCELLED'}
        _push_edit_undo(prefs)
        copy_items(prefs.pie_items, menu.entries)
        prefs.active_index = -1
        _redraw_preferences(context)
        return {'FINISHED'}


# =====================================================================
# 設定の共有(JSONへの書き出し / 読み込み)
#   ・書き出し: 共通 + 専用設定のあるモードを1つのJSONファイルにまとめる
#   ・読み込み: ファイルに入っているメニューだけを上書きする(入っていないメニューはそのまま)
#   ・他人が作ったファイルを読み込むと、ボタンから任意のオペレーターを実行できてしまうため、
#     スクリプト実行・終了・初期化などの危険なオペレーターは読み込まずに飛ばす
# =====================================================================
SHARE_FORMAT = "custom_pie_menu"
SHARE_FORMAT_VERSION = 1
SHARE_FIELDS = ("label", "icon", "idname", "props")

# 読み込み時に取り込まないオペレーターID
BLOCKED_IDNAMES = {
    "wm.quit_blender",
    "wm.read_factory_settings",
    "wm.read_homefile",
    "wm.open_mainfile",
    "wm.save_mainfile",
    "wm.save_userpref",
    "wm.url_open",
    "wm.url_open_preset",
}
BLOCKED_PREFIXES = ("script.", "preferences.addon_", "extensions.")


def is_blocked_idname(idname):
    return idname in BLOCKED_IDNAMES or idname.startswith(BLOCKED_PREFIXES)


def export_menu_items(items):
    """項目リストを、保存用の辞書のリストにする(8枠固定)"""
    result = []
    for i in range(MAX_ITEMS_PER_PIE):
        if i < len(items):
            it = items[i]
            result.append({f: getattr(it, f) for f in SHARE_FIELDS})
        else:
            result.append({f: "" for f in SHARE_FIELDS})
    return result


def build_share_data(prefs):
    menus = {}
    if len(prefs.pie_items) > 0:
        menus[COMMON_TARGET] = export_menu_items(prefs.pie_items)
    if len(prefs.shared_items) > 0:
        menus[SHARED_TARGET] = export_menu_items(prefs.shared_items)
    for menu in prefs.mode_menus:
        if len(menu.entries) > 0:
            menus[menu.mode_id] = export_menu_items(menu.entries)
    return {
        "format": SHARE_FORMAT,
        "format_version": SHARE_FORMAT_VERSION,
        "addon_version": list(ADDON_VERSION),
        "menus": menus,
    }


def _entry_has_blocked_idname(values):
    """項目そのもの、または『まとめた項目』の中身のどれかが、除外対象のオペレーターか。
    (まとめた項目は中身に複数の操作を持つので、外側のIDだけ見ると素通りしてしまう)
    """
    if is_blocked_idname(values["idname"]):
        return True
    if values["idname"] in MERGED_IDNAMES:
        return any(is_blocked_idname(step[2]) for step in get_cycle_steps(values["props"]))
    return False


def apply_share_menu(items, entries, block_unsafe=True):
    """保存用の辞書のリストを、8枠固定で項目リストへ書き込む。(取り込んだ数, 飛ばした数)を返す"""
    items.clear()
    imported = 0
    skipped = 0
    for i in range(MAX_ITEMS_PER_PIE):
        entry = entries[i] if i < len(entries) and isinstance(entries[i], dict) else {}
        item = items.add()
        values = {f: str(entry.get(f, "") or "") for f in SHARE_FIELDS}
        if block_unsafe and values["idname"] and _entry_has_blocked_idname(values):
            skipped += 1
            values = {f: "" for f in SHARE_FIELDS}
        for f in SHARE_FIELDS:
            setattr(item, f, values[f])
        item.cycle_index = 0
        if values["idname"]:
            imported += 1
    return imported, skipped


class PIE_OT_export_settings(bpy.types.Operator, ExportHelper):
    bl_idname = "pie_menu_prefs.export_settings"
    bl_label = "設定を書き出す"
    bl_description = "キーボードメニュー・サブメニューとモード別メニューの設定を、JSONファイルに書き出します(共有・バックアップ用)"

    filename_ext = ".json"
    filter_glob: bpy.props.StringProperty(default="*.json", options={'HIDDEN'})

    def invoke(self, context, event):
        if not self.filepath:
            self.filepath = "custom_pie_menu_settings.json"
        return super().invoke(context, event)

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        data = build_share_data(prefs)
        try:
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except OSError as e:
            self.report({'ERROR'}, f"書き出せませんでした: {e}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"{len(data['menus'])}個のメニューを書き出しました: {self.filepath}")
        return {'FINISHED'}


class PIE_OT_import_settings(bpy.types.Operator, ImportHelper):
    bl_idname = "pie_menu_prefs.import_settings"
    bl_label = "設定を読み込む"
    bl_description = (
        "書き出したJSONファイルから設定を読み込みます。"
        "ファイルに入っているメニューだけが上書きされます(信頼できるファイルだけ読み込んでください)"
    )

    filename_ext = ".json"
    filter_glob: bpy.props.StringProperty(default="*.json", options={'HIDDEN'})

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        try:
            with open(self.filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            self.report({'ERROR'}, f"読み込めませんでした: {e}")
            return {'CANCELLED'}

        if not isinstance(data, dict) or data.get("format") != SHARE_FORMAT:
            self.report({'ERROR'}, "このアドオンの設定ファイルではありません")
            return {'CANCELLED'}
        menus = data.get("menus")
        if not isinstance(menus, dict) or not menus:
            self.report({'ERROR'}, "ファイルにメニューの設定が入っていません")
            return {'CANCELLED'}

        known_modes = {mode_id for mode_id, _l, _k, _a in PIE_MODES}
        applied_menus = 0
        imported_total = 0
        skipped_total = 0
        unknown_modes = []
        for target, entries in menus.items():
            if not isinstance(entries, list):
                continue
            if target == COMMON_TARGET:
                items = prefs.pie_items
            elif target == SHARED_TARGET:
                items = prefs.shared_items
            elif target in known_modes:
                items = get_mode_menu(prefs, target, create=True).entries
            else:
                unknown_modes.append(str(target))
                continue
            imported, skipped = apply_share_menu(items, entries)
            applied_menus += 1
            imported_total += imported
            skipped_total += skipped

        prefs.active_index = -1
        prefs.key_scan_results.clear()
        prefs.key_scan_status = ""

        message = f"{applied_menus}個のメニュー({imported_total}項目)を読み込みました"
        if skipped_total:
            message += f" / 安全のため{skipped_total}項目を除外しました"
        if unknown_modes:
            message += f" / 未対応のため無視: {', '.join(unknown_modes)}"
        self.report({'WARNING'} if (skipped_total or unknown_modes) else {'INFO'}, message)
        _redraw_preferences(context)
        return {'FINISHED'}


# =====================================================================
# 設定の引き継ぎ(旧バージョン / 自動バックアップ)
#   ・Blenderはアドオンの設定を「モジュール名」ごとに保存するため、ファイル名やインストール方法
#     (単体ファイル→ZIP/拡張機能)が変わると、前の設定が見えなくなる
#   ・そこで、初めて有効化したとき(設定が空のとき)だけ、次の順で設定を取り込む
#       1. 自動バックアップ(このアドオンが無効化されるたびに保存している)
#       2. いま有効な旧バージョン(名前に custom_pie_menu を含むアドオン)の設定
#       3. どちらも無ければ、初期設定
#   ・旧バージョンの内容は「そのまま」取り込む(危険なオペレーターの除外はしない。自分の設定のため)
#   ・旧バージョンに専用設定が無かったモードは空のままにする(=旧バージョンと同じく共通メニューを使う)
# =====================================================================
LEGACY_NAME_KEY = "custom_pie_menu"
BACKUP_FILENAME = "settings_backup.json"


def _is_legacy_addon_key(key):
    return key != __name__ and LEGACY_NAME_KEY in key.split(".")[-1]


def find_enabled_legacy_addons():
    """いま有効な『別のCustom Pie Menu』(旧バージョン)の名前一覧"""
    try:
        return sorted(k for k in bpy.context.preferences.addons.keys() if _is_legacy_addon_key(k))
    except Exception:
        return []


def _snapshot_items(items):
    return [{f: str(getattr(it, f, "") or "") for f in SHARE_FIELDS} for it in items]


def snapshot_legacy_settings():
    """有効な旧バージョンの設定を、普通のPythonの辞書として取り出す(無ければ None)。
    同名のクラスで上書きされる前に読むため、自分のクラスを登録する『前』に呼ぶこと。
    旧バージョンが複数有効なときは、使っている項目が一番多いものを選ぶ。
    """
    best = None
    best_score = (-1, "")
    for key in find_enabled_legacy_addons():
        try:
            prefs = bpy.context.preferences.addons[key].preferences
            if prefs is None or not hasattr(prefs, "pie_items"):
                continue
            menus = {}
            common = _snapshot_items(prefs.pie_items)
            if common:
                menus[COMMON_TARGET] = common
            shared = _snapshot_items(getattr(prefs, "shared_items", []))
            if shared:
                menus[SHARED_TARGET] = shared
            for menu in getattr(prefs, "mode_menus", []):
                entries = _snapshot_items(menu.entries)
                if entries:
                    menus[menu.mode_id] = entries
        except Exception:
            continue
        used = sum(1 for entries in menus.values() for e in entries if e["idname"])
        if menus and (used, key) > best_score:
            best = {"source": key, "menus": menus}
            best_score = (used, key)
    return best


def backup_file_path():
    try:
        # 拡張機能: アップデートしても残る、このアドオン専用のユーザーフォルダ
        folder = bpy.utils.extension_path_user(__package__, path="", create=True)
    except Exception:
        # 拡張機能としてインストールされていない場合(単体ファイル等)
        folder = bpy.utils.user_resource('CONFIG', path="", create=True)
    return os.path.join(folder, BACKUP_FILENAME)


def _write_backup(menus, source=""):
    path = backup_file_path()
    data = {
        "format": SHARE_FORMAT,
        "format_version": SHARE_FORMAT_VERSION,
        "addon_version": list(ADDON_VERSION),
        "source": source,
        "menus": menus,
    }
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)  # 書き込み途中で止まっても、前のバックアップを壊さない


def save_backup(prefs):
    """現在の設定を自動バックアップに保存する(失敗しても、アドオンの動作には影響させない)"""
    try:
        _write_backup(build_share_data(prefs)["menus"], source="auto")
    except Exception as e:
        print(f"[Custom Pie Menu] 自動バックアップを保存できませんでした: {e}")


def load_backup():
    try:
        with open(backup_file_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None
    if not isinstance(data, dict) or data.get("format") != SHARE_FORMAT:
        return None
    menus = data.get("menus")
    if not isinstance(menus, dict) or not menus:
        return None
    # 旧バージョンから書き出したバックアップなら、その元の名前を引き継ぎ元として見せる
    source = data.get("source")
    return {"source": source if source and source != "auto" else "自動バックアップ", "menus": menus}


def prefs_is_blank(prefs):
    """一度も設定が入っていない状態か。
    (項目を全部空にした場合でも枠は8個残るので、『空にした』と『未設定』は区別できる)
    """
    return (len(prefs.pie_items) == 0
            and len(getattr(prefs, "shared_items", [])) == 0
            and all(len(m.entries) == 0 for m in prefs.mode_menus))


def restore_settings(prefs, snapshot):
    known = {mode[0] for mode in PIE_MODES}
    # 先に全モードの枠を『空で』作る。これをしないと、あとの ensure_mode_menus が
    # 新しい初期設定を勝手に入れてしまい、旧バージョンの動きと変わってしまう
    for mode_id in known:
        get_mode_menu(prefs, mode_id, create=True)
    for target, entries in snapshot["menus"].items():
        if not isinstance(entries, list):
            continue
        if target == COMMON_TARGET:
            items = prefs.pie_items
        elif target == SHARED_TARGET:
            items = prefs.shared_items
        elif target in known:
            items = get_mode_menu(prefs, target, create=True).entries
        else:
            continue
        apply_share_menu(items, entries, block_unsafe=False)
    prefs.restored_from = snapshot["source"]


# =====================================================================
# キー検出機能
# =====================================================================
MODE_KEYMAPS = {
    mode_id: keymaps + COMMON_KEYMAPS_BY_AREA.get(area_type, [])
    for mode_id, _label, keymaps, area_type in PIE_MODES
}
MODE_KEYMAPS[COMMON_TARGET] = list(COMMON_SCAN_KEYMAPS)


def serialize_kmi_properties(kmi):
    if not kmi.properties:
        return ""
    parts = []
    for key in kmi.properties.keys():
        try:
            value = getattr(kmi.properties, key)
            if not isinstance(value, (str, int, float, bool)) and hasattr(value, "__len__"):
                try:
                    value = tuple(value)
                except Exception:
                    pass
            parts.append(f"{key}={value!r}")
        except Exception:
            continue
    return ", ".join(parts)


def build_specific_label_and_icon(kmi):
    base = kmi.name if kmi.name else kmi.idname
    if not kmi.properties or not kmi.properties.keys():
        return base, ""

    if kmi.idname == "object.modifier_add" and "type" in kmi.properties.keys():
        try:
            mod_type = getattr(kmi.properties, "type")
            mod_label, mod_icon = resolve_modifier_type_info(mod_type)
            if mod_label:
                return mod_label, mod_icon
        except Exception:
            pass
    elif kmi.idname == "object.modifier_add_node_group" and "relative_asset_identifier" in kmi.properties.keys():
        try:
            rel_id = getattr(kmi.properties, "relative_asset_identifier")
            asset_label = extract_node_group_asset_label(rel_id)
            if asset_label:
                return asset_label, "NODETREE"
        except Exception:
            pass

    extras = []
    for key in kmi.properties.keys():
        try:
            value = getattr(kmi.properties, key)
        except Exception:
            continue
        if isinstance(value, bool):
            if value:
                extras.append(key)
            continue
        extras.append(f"{key}={value}")

    if extras:
        return f"{base}({' / '.join(extras)})", ""
    return base, ""


def find_keymap_matches(evt_type, shift, ctrl, alt, oskey, mode):
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.user
    if not kc:
        return []

    base_names = MODE_KEYMAPS.get(mode, ["3D View"]) if mode != 'ANY' else [km.name for km in kc.keymaps]
    priority_globals = ["Screen", "Window", "Property Editor", "3D View Generic"]
    km_names = []
    for name in base_names + priority_globals:
        if name not in km_names:
            km_names.append(name)

    results = []
    seen = set()
    for km_name in km_names:
        km = kc.keymaps.get(km_name)
        if not km:
            continue
        for kmi in km.keymap_items:
            if not kmi.active or kmi.map_type != 'KEYBOARD':
                continue
            if kmi.type != evt_type or kmi.value not in ('PRESS', 'ANY'):
                continue
            if kmi.shift != shift or kmi.ctrl != ctrl or kmi.alt != alt or kmi.oskey != oskey:
                continue

            props_str = serialize_kmi_properties(kmi)
            dedup_key = (kmi.idname, props_str)
            if dedup_key in seen:
                continue
            seen.add(dedup_key)

            label, icon = build_specific_label_and_icon(kmi)
            results.append((km_name, kmi.idname, label, icon, props_str))
    return results


def describe_event(event):
    mods = []
    if event.ctrl:
        mods.append("Ctrl")
    if event.shift:
        mods.append("Shift")
    if event.alt:
        mods.append("Alt")
    if event.oskey:
        mods.append("Cmd/Win")
    mods.append(event.type)
    return " + ".join(mods)



def _apply_scanned_item(prefs, label, icon, idname, props_str):
    """キー検出の結果を入れる。空きマスがあればそこへ(選択中が空きならそこ)、
    空きが無ければ選択中へ上書き。どちらもアンドゥで戻せる"""
    items = get_edit_items(prefs, create=True)
    if items is None:
        return None
    if len(items) == 0:
        for _ in range(MAX_ITEMS_PER_PIE):
            clear_item_fields(items.add())
    idx = prefs.active_index
    if not (0 <= idx < len(items)) or (items[idx].idname
                                       and items[idx].idname != DISABLED_IDNAME):
        empty = find_empty_slot(items)
        if empty is not None:
            idx = empty
        elif not (0 <= idx < len(items)):
            return None
    _push_edit_undo(prefs)
    item = items[idx]
    item.label = label
    if icon:
        item.icon = icon
    item.idname = idname
    item.props = props_str
    item.cycle_index = 0
    prefs.active_index = idx
    save_backup(prefs)
    return idx


class PIE_OT_key_scan(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.key_scan"
    bl_label = "キーを検出"

    _ignore_types = {
        'TIMER', 'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'WINDOW_DEACTIVATE',
        'LEFT_SHIFT', 'RIGHT_SHIFT', 'LEFT_CTRL', 'RIGHT_CTRL',
        'LEFT_ALT', 'RIGHT_ALT', 'OSKEY',
    }

    def invoke(self, context, event):
        prefs = context.preferences.addons[__name__].preferences
        prefs.key_scan_status = "キーを押してください… (Escでキャンセル)"
        prefs.key_scan_results.clear()
        _redraw_preferences(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        prefs = context.preferences.addons[__name__].preferences
        if event.type == 'ESC':
            prefs.key_scan_status = "キャンセルしました"
            _redraw_preferences(context)
            return {'CANCELLED'}
        if event.value != 'PRESS' or event.type in self._ignore_types:
            return {'RUNNING_MODAL'}

        try:
            matches = find_keymap_matches(
                event.type, event.shift, event.ctrl, event.alt, event.oskey, prefs.scan_mode
            )
        except Exception as e:
            prefs.key_scan_status = f"検出中にエラーが発生しました: {e}"
            _redraw_preferences(context)
            return {'FINISHED'}
        key_desc = describe_event(event)
        prefs.key_scan_results.clear()

        if len(matches) == 0:
            prefs.key_scan_status = f"「{key_desc}」に一致するショートカットが見つかりませんでした"
        elif len(matches) == 1:
            km_name, idname, label, icon, props_str = matches[0]
            idx = _apply_scanned_item(prefs, label, icon, idname, props_str)
            if idx is not None:
                prefs.key_scan_status = (f"「{key_desc}」→ {label} ({idname}) を"
                                         f"{direction_label(idx)}に自動適用しました(Ctrl+Zで戻せます)")
            else:
                prefs.key_scan_status = f"「{key_desc}」→ {label} ({idname}) を入れるマスがありません"
        else:
            for km_name, idname, label, icon, props_str in matches:
                r = prefs.key_scan_results.add()
                r.keymap_name = km_name
                r.idname = idname
                r.label = label
                r.icon = icon
                r.props = props_str
            prefs.key_scan_status = f"「{key_desc}」に{len(matches)}件ヒットしました。下から選んでください"

        _redraw_preferences(context)
        return {'FINISHED'}


class PIE_OT_key_scan_apply(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.key_scan_apply"
    bl_label = "この内容を適用"

    index: bpy.props.IntProperty()

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        if not (0 <= self.index < len(prefs.key_scan_results)):
            return {'CANCELLED'}
        result = prefs.key_scan_results[self.index]
        idx = _apply_scanned_item(prefs, result.label, result.icon,
                                  result.idname, result.props)
        if idx is not None:
            prefs.key_scan_status = (f"{result.label} を{direction_label(idx)}に"
                                     f"適用しました(Ctrl+Zで戻せます)")
        else:
            prefs.key_scan_status = f"{result.label} を入れるマスがありません"
        prefs.key_scan_results.clear()
        _redraw_preferences(context)
        return {'FINISHED'}


def _press_key_label(key, shift, ctrl, alt, oskey):
    mods = []
    if ctrl:
        mods.append("Ctrl")
    if shift:
        mods.append("Shift")
    if alt:
        mods.append("Alt")
    if oskey:
        mods.append("Cmd/Win")
    mods.append(key)
    return " + ".join(mods) + "キー"


_KEY_TEXT_NAMES = {
    'SLASH': '/', 'BACK_SLASH': '\\', 'MINUS': '-', 'PLUS': '+',
    'PERIOD': '.', 'COMMA': ',', 'SEMI_COLON': ';', 'QUOTE': "'",
    'ACCENT_GRAVE': '`', 'EQUAL': '=', 'LEFT_BRACKET': '[',
    'RIGHT_BRACKET': ']', 'HOME': 'HOME', 'END': 'END',
    'INSERT': 'INSERT', 'PAGE_UP': 'PageUp', 'PAGE_DOWN': 'PageDown',
    'SPACE': 'Space', 'RET': 'Enter', 'ESC': 'Esc', 'TAB': 'Tab',
    'BACK_SPACE': 'Backspace', 'DEL': 'Delete',
    'LEFT_ARROW': '←', 'RIGHT_ARROW': '→', 'UP_ARROW': '↑', 'DOWN_ARROW': '↓',
    'NUMPAD_PLUS': '+', 'NUMPAD_MINUS': '-', 'NUMPAD_PERIOD': '.',
    'NUMPAD_SLASH': '/', 'NUMPAD_ASTERIX': '*', 'NUMPAD_ENTER': 'Enter',
}
for _d in range(10):
    _KEY_TEXT_NAMES[f'NUMPAD_{_d}'] = str(_d)


def _press_key_display(key, shift, ctrl, alt, oskey):
    """(表示テキスト, アイコン名)。英数字/Fキーは四角アイコン+「キー」、
    記号やHOME等はそのまま「\\キー」形式。テンキーは末尾に(テンキー)。"""
    mods = []
    if ctrl:
        mods.append("Ctrl")
    if shift:
        mods.append("Shift")
    if alt:
        mods.append("Alt")
    if oskey:
        mods.append("Cmd/Win")
    mod_text = " + ".join(mods)
    is_numpad = key.startswith('NUMPAD_')
    suffix = "(テンキー)" if is_numpad else ""
    icon = ""
    if len(key) == 1 and key.isalnum():
        text = f"[{key}] キー" + suffix
    elif key.startswith('F') and key[1:].isdigit():
        text = f"[{key}] キー" + suffix
    else:
        name = _KEY_TEXT_NAMES.get(key, key)
        text = f"{name}キー{suffix}"
    if mod_text:
        text = f"{mod_text} + {text}"
    return "⌨ " + text, icon


def _resolve_press_key(key, shift, ctrl, alt, oskey, mode_id):
    matches = find_keymap_matches(key, shift, ctrl, alt, oskey, mode_id)
    return matches[0] if matches else None


class PIE_OT_press_key(bpy.types.Operator):
    bl_idname = PRESS_KEY_IDNAME
    bl_label = "キー入力"
    bl_description = "今のモード/エディターでこのキーが割り当てられている操作を実行します"

    key: bpy.props.StringProperty(default="G")
    shift: bpy.props.BoolProperty(default=False)
    ctrl: bpy.props.BoolProperty(default=False)
    alt: bpy.props.BoolProperty(default=False)
    oskey: bpy.props.BoolProperty(default=False)
    label_mode: bpy.props.StringProperty(default="KEY")

    def execute(self, context):
        mode_id = _invoked_mode_id if _invoked_mode_id else resolve_active_mode_id(context)
        match = _resolve_press_key(self.key, self.shift, self.ctrl,
                                   self.alt, self.oskey, mode_id)
        if match is None:
            self.report({'WARNING'},
                        f"{_press_key_label(self.key, self.shift, self.ctrl, self.alt, self.oskey)}"
                        "に一致する操作がこの場所にありません")
            return {'CANCELLED'}
        _km_name, idname, label, _icon, props_str = match
        if idname == PRESS_KEY_IDNAME:
            self.report({'WARNING'}, "キー入力項目が自分自身を呼んでいます")
            return {'CANCELLED'}
        try:
            category, action = idname.split(".", 1)
            op = getattr(getattr(bpy.ops, category), action)
            kwargs = parse_props_string(props_str)
            with context.temp_override(window=context.window, area=context.area,
                                       region=context.region):
                result = op('INVOKE_DEFAULT', **kwargs)
        except Exception as e:
            self.report({'WARNING'}, f"「{label}」を実行できませんでした: {e}")
            return {'CANCELLED'}
        return result if result else {'FINISHED'}


class PIE_OT_key_register(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.key_register"
    bl_label = "キー入力として登録"
    bl_description = "次に押したキーを、モードごとに中身が変わる項目として登録します"

    _ignore_types = PIE_OT_key_scan._ignore_types

    def invoke(self, context, event):
        prefs = context.preferences.addons[__name__].preferences
        prefs.key_scan_status = "登録するキーを押してください… (Escでキャンセル)"
        _redraw_preferences(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        prefs = context.preferences.addons[__name__].preferences
        if event.type == 'ESC':
            prefs.key_scan_status = "キャンセルしました"
            _redraw_preferences(context)
            return {'CANCELLED'}
        if event.value != 'PRESS' or event.type in self._ignore_types:
            return {'RUNNING_MODAL'}
        if 'MOUSE' in event.type or event.type in ('WHEELUPMOUSE', 'WHEELDOWNMOUSE'):
            return {'RUNNING_MODAL'}
        label = _press_key_display(event.type, event.shift, event.ctrl,
                                   event.alt, event.oskey)[0]
        props_str = (f"key={event.type!r}, shift={event.shift}, ctrl={event.ctrl}, "
                     f"alt={event.alt}, oskey={event.oskey}, "
                     f"label_mode={prefs.key_label_mode!r}")
        icon = ""
        idx = _apply_scanned_item(prefs, label, icon, PRESS_KEY_IDNAME, props_str)
        if idx is not None:
            prefs.key_scan_status = (f"「{label}」を{direction_label(idx)}に登録しました"
                                     "(Ctrl+Zで戻せます)")
        else:
            prefs.key_scan_status = f"「{label}」を入れるマスがありません"
        _redraw_preferences(context)
        return {'FINISHED'}


def _strikethrough(text):
    # Blenderのフォントでは結合取り消し線が豆腐になるため✕で示す
    return "✕ " + text


class PIE_OT_toggle_disabled(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.toggle_disabled"
    bl_label = "キーボードメニューの項目を無効化"
    bl_description = "この方向ではキーボードメニューの項目を出さないようにします"

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        item = get_active_item(prefs)
        if item is None or prefs.edit_target == SHARED_TARGET:
            return {'CANCELLED'}
        _push_edit_undo(prefs)
        if item.idname == DISABLED_IDNAME:
            clear_item_fields(item)
        elif not item.idname:
            item.idname = DISABLED_IDNAME
            item.label = ""
            item.icon = ""
            item.props = ""
        else:
            return {'CANCELLED'}
        save_backup(prefs)
        _redraw_preferences(context)
        return {'FINISHED'}


class PIE_OT_set_key_label_mode(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.set_key_label_mode"
    bl_label = "キー入力項目の表記を切り替え"

    mode: bpy.props.StringProperty(default="KEY")

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        item = get_active_item(prefs)
        if item is None or item.idname != PRESS_KEY_IDNAME:
            return {'CANCELLED'}
        parsed = parse_props_string(item.props)
        parsed["label_mode"] = self.mode
        _push_edit_undo(prefs)
        item.props = ", ".join(f"{k}={v!r}" for k, v in parsed.items())
        save_backup(prefs)
        _redraw_preferences(context)
        return {'FINISHED'}


# =====================================================================
# パス解決・ON/OFF設定のまとめ切り替え
# =====================================================================
def _operator_identifier_to_idname(identifier):
    if "_OT_" not in identifier:
        return identifier.lower()
    category, action = identifier.split("_OT_", 1)
    return f"{category.lower()}.{action.lower()}"


_ID_CONTEXT_MAP = {
    'Object': 'object', 'Scene': 'scene', 'Mesh': 'object.data',
    'Armature': 'object.data', 'Camera': 'object.data', 'Light': 'object.data',
    'Material': 'object.active_material', 'World': 'scene.world',
}


def _resolve_context_data_path(pointer, prop):
    try:
        id_data = pointer.id_data
        rel_path = pointer.path_from_id(prop.identifier)
    except Exception:
        return None
    prefix = _ID_CONTEXT_MAP.get(type(id_data).__name__)
    if not prefix or not rel_path:
        return None
    return f"{prefix}.{rel_path}"


TOGGLE_PROPS_IDNAME = "pie_menu_prefs.toggle_props"
CYCLE_ITEMS_IDNAME = "pie_menu_prefs.cycle_items"
# 「まとめた項目」には2つの動き方がある。どちらも中身(steps)の形式は同じで、idname だけが違う
#   サイクル: 押すたびに次の項目へ入れ替えながら1つずつ実行 / 一括: 押すと登録順にすべて実行
RUN_ALL_ITEMS_IDNAME = "pie_menu_prefs.run_all_items"
SET_MERGE_MODE_IDNAME = "pie_menu_prefs.set_merge_mode"
MERGED_IDNAMES = (CYCLE_ITEMS_IDNAME, RUN_ALL_ITEMS_IDNAME)
RUN_ALL_ICON = 'LINENUMBERS_ON'
PROPERTIES_TAB_SET_IDNAME = "pie_menu_prefs.set_properties_tab"
PREFERENCES_SECTION_SET_IDNAME = "pie_menu_prefs.set_preferences_section"
PREFERENCES_VALUE_SET_IDNAME = "pie_menu_prefs.set_preferences_value"

_VIEW3D_POINTER_PATHS = {
    'SpaceView3D': "space_data",
    'View3DOverlay': "space_data.overlay",
    'SpaceImageEditor': "space_data",
}


def _resolve_view3d_data_path(pointer, prop):
    try:
        base = _VIEW3D_POINTER_PATHS.get(pointer.bl_rna.identifier)
    except Exception:
        return None
    return f"{base}.{prop.identifier}" if base else None


# プリファレンス画面の設定(チェックボックス・列挙・数値等)を右クリックで
# 拾えるようにするための、ポインタ型 → context からの data_path 対応表。
# Preferences は ID ではないため path_from_id が使えず、通常の解決では拾えない
_PREFERENCES_POINTER_PATHS = {
    'Preferences': "preferences",
    'PreferencesView': "preferences.view",
    'PreferencesEdit': "preferences.edit",
    'PreferencesInput': "preferences.inputs",
    'WalkNavigation': "preferences.inputs.walk_navigation",
    'XrNavigation': "preferences.inputs.xr_navigation",
    'PreferencesKeymap': "preferences.keymap",
    'PreferencesFilePaths': "preferences.filepaths",
    'PreferencesAssetLibraries': "preferences.asset_libraries",
    'PreferencesExtensions': "preferences.extensions",
    'PreferencesSystem': "preferences.system",
    'PreferencesApps': "preferences.apps",
    'PreferencesExperimental': "preferences.experimental",
}


def _resolve_preferences_data_path(pointer, prop):
    try:
        base = _PREFERENCES_POINTER_PATHS.get(pointer.bl_rna.identifier)
    except Exception:
        base = None
    if base is None:
        # アドオンのプリファレンス(と、その直下のPropertyGroup)も拾う
        try:
            for key, addon in bpy.context.preferences.addons.items():
                addon_prefs = addon.preferences
                if addon_prefs is None:
                    continue
                if addon_prefs == pointer:
                    base = f"preferences.addons[{key!r}].preferences"
                    break
                for sub_prop in addon_prefs.bl_rna.properties:
                    if sub_prop.type != 'POINTER' or sub_prop.identifier == 'rna_type':
                        continue
                    try:
                        if getattr(addon_prefs, sub_prop.identifier) == pointer:
                            base = f"preferences.addons[{key!r}].preferences.{sub_prop.identifier}"
                            break
                    except Exception:
                        continue
                if base is not None:
                    break
        except Exception:
            base = None
    return f"{base}.{prop.identifier}" if base else None


def _capture_view3d_bool_path(context):
    prop = getattr(context, "button_prop", None)
    pointer = getattr(context, "button_pointer", None)
    if prop is None or pointer is None or prop.type != 'BOOLEAN':
        return None
    return _resolve_view3d_data_path(pointer, prop) or _resolve_preferences_data_path(pointer, prop)


def split_data_paths(text):
    return [p.strip() for p in (text or "").split(",") if p.strip()]


def _resolve_owner_and_name(context, path):
    # "preferences.addons['module'].preferences.prop" のような
    # 角括弧キーを含むパスも辿れるようにする
    tokens = re.findall(r"\[('[^']*'|\"[^\"]*\"|\d+)\]|([^.\[\]]+)", path)
    parts = []
    for bracket, plain in tokens:
        if bracket:
            parts.append(ast.literal_eval(bracket) if bracket[0] in '\'"' else int(bracket))
        else:
            parts.append(plain)
    if not parts or any(isinstance(p, str) and (not p or p.startswith("_")) for p in parts):
        raise ValueError(path)
    obj = context
    for name in parts[:-1]:
        obj = obj[name] if isinstance(name, (str, int)) and not hasattr(obj, str(name)) else getattr(obj, name)
    return obj, parts[-1]


def read_context_path(context, path):
    try:
        owner, name = _resolve_owner_and_name(context, path)
        return getattr(owner, name)
    except Exception:
        return None


def read_bool_path(context, path):
    value = read_context_path(context, path)
    return value if isinstance(value, bool) else None


def write_bool_path(context, path, value):
    try:
        owner, name = _resolve_owner_and_name(context, path)
        setattr(owner, name, value)
        return True
    except Exception:
        return False


def is_group_on(context, data_paths_text):
    states = [read_bool_path(context, p) for p in split_data_paths(data_paths_text)]
    states = [s for s in states if s is not None]
    return bool(states) and all(states)


class PIE_OT_toggle_props(bpy.types.Operator):
    bl_idname = TOGGLE_PROPS_IDNAME
    bl_label = "設定をまとめて切り替え"

    data_paths: bpy.props.StringProperty(name="対象の設定")

    def execute(self, context):
        readable = []
        for p in split_data_paths(self.data_paths):
            state = read_bool_path(context, p)
            if state is not None:
                readable.append((p, state))
        if not readable:
            self.report({'WARNING'}, "対象の設定を読み取れません")
            return {'CANCELLED'}

        new_value = not all(state for _p, state in readable)
        for p, _state in readable:
            write_bool_path(context, p, new_value)
        return {'FINISHED'}


class PIE_OT_set_preferences_value(bpy.types.Operator):
    # wm.context_set_* は preferences.* のパスだと値は変わるのに
    # CANCELLEDを返すため、プリファレンス設定専用に自前で設定する
    bl_idname = PREFERENCES_VALUE_SET_IDNAME
    bl_label = "プリファレンス設定を変更"

    data_path: bpy.props.StringProperty(name="対象の設定")
    value: bpy.props.StringProperty(name="値")

    def execute(self, context):
        try:
            parsed = ast.literal_eval(self.value)
            owner, name = _resolve_owner_and_name(context, self.data_path)
            setattr(owner, name, parsed)
        except Exception as e:
            self.report({'WARNING'}, f"設定を変更できませんでした: {e}")
            return {'CANCELLED'}
        return {'FINISHED'}


# =====================================================================
# 選択するたびに中身が入れ替わる単一ボタン実行機構
# =====================================================================
_AUTO_SMOOTH_NAMES = ("Smooth by Angle", "スムーズ(角度)", "スムーズ (角度)", "Auto Smooth")


def _find_auto_smooth_modifiers(obj):
    found = []
    if obj is None or not hasattr(obj, "modifiers"):
        return found
    for m in obj.modifiers:
        if m.type == 'NODES':
            ng_name = m.node_group.name if getattr(m, "node_group", None) else ""
            if any(k in m.name or k in ng_name for k in _AUTO_SMOOTH_NAMES):
                found.append(m)
    return found


def _remove_auto_smooth_from_selected(context):
    targets = list(getattr(context, "selected_objects", []) or [])
    active = getattr(context, "active_object", None)
    if active and active not in targets:
        targets.append(active)
    for obj in targets:
        if obj is None or obj.type != 'MESH':
            continue
        for m in _find_auto_smooth_modifiers(obj):
            try:
                obj.modifiers.remove(m)
            except Exception:
                pass
        if hasattr(obj.data, "use_auto_smooth"):
            try:
                obj.data.use_auto_smooth = False
            except Exception:
                pass


def _execute_operator_by_idname(context, idname, props_str):
    if idname in ("object.shade_smooth", "object.shade_flat"):
        _remove_auto_smooth_from_selected(context)

    if "." not in idname:
        return False
    cat_name, op_name = idname.split(".", 1)
    cat = getattr(bpy.ops, cat_name, None)
    op_func = getattr(cat, op_name, None) if cat else None
    if op_func is None:
        return False

    kwargs = parse_props_string(props_str)
    try:
        op_func(**kwargs)
        return True
    except Exception:
        try:
            op_func('INVOKE_DEFAULT', **kwargs)
            return True
        except Exception:
            return False


def get_cycle_steps(props_str):
    steps = parse_props_string(props_str).get("steps", [])
    result = []
    if isinstance(steps, (list, tuple)):
        for s in steps:
            if isinstance(s, (list, tuple)) and len(s) == 4:
                result.append((str(s[0]), str(s[1]), str(s[2]), str(s[3])))
    return result


def cycle_display_label(item_label, index, fallback):
    """サイクル項目の表示名。

    「ターンテーブル / トラックボール」のように / で仕切って命名してあれば、
    現在の順番に対応する部分だけを表示する(全部並べるのは一括のときだけ)。
    / が無ければ表示名そのまま、表示名が空ならステップ名。
    仕切りの数が中身より少なくて対応する部分が無い順番では、
    別の部分を流用せずステップ名に戻す(表示と中身のズレ防止)。
    """
    if not item_label:
        return fallback
    parts = [part.strip() for part in item_label.split("/") if part.strip()]
    if len(parts) > 1:
        return parts[index] if index < len(parts) else fallback
    return item_label


def merged_display_labels(item_label, steps):
    """一括項目の各ステップの表示名。

    / で仕切った命名の数が中身の数と合っていればその名前を使い、
    合っていなければステップ名のままにする(表示と中身のズレ防止)。
    """
    parts = [part.strip() for part in (item_label or "").split("/") if part.strip()]
    if len(parts) == len(steps) and len(parts) > 1:
        return parts
    return [step[0] for step in steps]


class PIE_OT_cycle_items(bpy.types.Operator):
    bl_idname = CYCLE_ITEMS_IDNAME
    bl_label = "項目を実行して次の項目へ入れ替え"
    bl_description = "現在表示されている項目を実行し、次回開いたときのボタンの中身を次の項目に入れ替えます"

    steps_data: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})
    slot_index: bpy.props.IntProperty(default=-1, options={'SKIP_SAVE'})
    mode_id: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})

    def execute(self, context):
        steps = get_cycle_steps(self.steps_data)
        if not steps:
            self.report({'WARNING'}, "切り替え項目が設定されていません")
            return {'CANCELLED'}

        prefs = context.preferences.addons[__name__].preferences
        items = resolve_pie_items(prefs, self.mode_id)
        item = items[self.slot_index] if (items is not None and 0 <= self.slot_index < len(items)) else None

        current_idx = (item.cycle_index % len(steps)) if item is not None else 0
        label, _icon, idname, step_props = steps[current_idx]

        if not _execute_operator_by_idname(context, idname, step_props):
            self.report({'WARNING'}, f"「{label}」を実行できませんでした")
            return {'CANCELLED'}

        # 選択(実行)するたびに、次回表示される中身を次のインデックス(0始まり)へ入れ替える
        if item is not None:
            item.cycle_index = (current_idx + 1) % len(steps)

        # 中身のオペレーターのreportはステータスバーに出ないため、
        # 実行したことが分かるよう、ここで表示する
        disp_label = cycle_display_label(item.label if item is not None else "", current_idx, label)
        self.report({'INFO'}, f"「{disp_label}」を実行しました")
        return {'FINISHED'}


class PIE_OT_run_all_items(bpy.types.Operator):
    bl_idname = RUN_ALL_ITEMS_IDNAME
    bl_label = "まとめた項目を登録順にすべて実行"
    bl_description = "まとめた項目を、登録した順にすべて実行します"
    # 1回押した分を、Ctrl+Z 1回でまとめて元に戻せるようにする
    bl_options = {'REGISTER', 'UNDO'}

    steps_data: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})
    item_label: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})

    def execute(self, context):
        steps = get_cycle_steps(self.steps_data)
        if not steps:
            self.report({'WARNING'}, "まとめた項目が設定されていません")
            return {'CANCELLED'}

        # 実行後の表示も、付けた名前(/ で仕切った部分)で出す
        disp_labels = merged_display_labels(self.item_label, steps)
        done_labels = []
        failed = []
        # 登録した順(リストの上から)に実行する。1つ失敗しても残りは続けて実行する
        for (label, _icon, idname, step_props), disp_label in zip(steps, disp_labels):
            if _execute_operator_by_idname(context, idname, step_props):
                done_labels.append(disp_label)
            else:
                failed.append(disp_label)

        if failed:
            self.report({'WARNING'}, f"{len(failed)}件を実行できませんでした: {', '.join(failed)}")
        elif done_labels:
            # 中身のオペレーターのreportはステータスバーに出ないため、ここで表示する
            self.report({'INFO'}, f"まとめた項目を実行しました: {', '.join(done_labels)}")
        return {'FINISHED'} if done_labels else {'CANCELLED'}


class PIE_OT_set_merge_mode(bpy.types.Operator):
    bl_idname = SET_MERGE_MODE_IDNAME
    bl_label = "まとめ方を切り替え"
    bl_description = "選択中の『まとめた項目』を、サイクル(押すたびに次へ)か一括(登録順にすべて実行)かに切り替えます"

    mode: bpy.props.EnumProperty(
        items=[
            ('CYCLE', "サイクル", "押すたびに次の項目へ入れ替えながら、1つずつ実行します"),
            ('ALL', "一括", "押すと、登録した順にすべて実行します"),
        ],
        default='CYCLE',
        options={'SKIP_SAVE'},
    )

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        item = get_active_item(prefs)
        if item is None or item.idname not in MERGED_IDNAMES:
            self.report({'WARNING'}, "まとめた項目を選択してください")
            return {'CANCELLED'}

        if self.mode == 'ALL':
            new_idname, new_icon, old_icon = RUN_ALL_ITEMS_IDNAME, RUN_ALL_ICON, CYCLE_ICON
        else:
            new_idname, new_icon, old_icon = CYCLE_ITEMS_IDNAME, CYCLE_ICON, RUN_ALL_ICON

        if item.idname != new_idname:
            item.idname = new_idname
            # アイコンは、前のまとめ方の標準アイコンのままのときだけ入れ替える(自分で選んだ物は残す)
            if not item.icon or item.icon == old_icon:
                item.icon = new_icon
            item.cycle_index = 0
        _redraw_preferences(context)
        return {'FINISHED'}


class PIE_OT_merge_into_active(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.merge_into_active"
    bl_label = "直前のパイ項目を合わせる"
    bl_description = "この操作を、直前に編集したパイメニューの枠に合わせます"

    captured_label: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})
    captured_icon: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})
    captured_idname: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})
    captured_props: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})
    captured_bool_path: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        item = get_active_item(prefs)
        if item is None or not item.idname:
            self.report({'WARNING'}, "先に1つ目の項目を追加してください")
            return {'CANCELLED'}

        if self.captured_idname:
            label = self.captured_label
            icon = self.captured_icon
            idname = self.captured_idname
            props_str = self.captured_props
            bool_path = self.captured_bool_path
        else:
            label, icon, idname, props_str = _capture_button_info(context)
            bool_path = _capture_view3d_bool_path(context) or ""

        if not idname:
            self.report({'WARNING'}, "この項目は自動取得できませんでした")
            return {'CANCELLED'}

        if item.idname == TOGGLE_PROPS_IDNAME and bool_path:
            paths = split_data_paths(parse_props_string(item.props).get("data_paths", ""))
            if bool_path in paths:
                self.report({'INFO'}, "すでに入っています")
                return {'CANCELLED'}
            _push_edit_undo(prefs)
            paths.append(bool_path)
            joined = ",".join(paths)
            item.props = f"data_paths={joined!r}"
            self.report({'INFO'}, f"「{item.label}」に合わせました(合計{len(paths)}件)")
            save_backup(prefs)
            _redraw_preferences(context)
            return {'FINISHED'}

        new_step = (label or idname, icon or "", idname, props_str or "")
        if item.idname in MERGED_IDNAMES:
            steps = get_cycle_steps(item.props)
        else:
            first_step = (item.label or item.idname, item.icon or "", item.idname, item.props or "")
            steps = [first_step]
            item.cycle_index = 0

        for _lbl, _ico, sid, sprops in steps:
            if sid == new_step[2] and sprops == new_step[3]:
                self.report({'INFO'}, "すでに同じ操作が合わされています")
                return {'CANCELLED'}

        _push_edit_undo(prefs)
        steps.append(new_step)
        if item.idname not in MERGED_IDNAMES:
            # 初めてまとめるときだけ、サイクルにする(あとから設定画面で一括に切り替えられる)
            item.idname = CYCLE_ITEMS_IDNAME
            item.icon = CYCLE_ICON
        item.props = f"steps={steps!r}"
        item.label = " / ".join(s[0] for s in steps)
        self.report({'INFO'}, f"直前の項目に合わせました(合計{len(steps)}件: {item.label})")
        save_backup(prefs)
        _redraw_preferences(context)
        return {'FINISHED'}


# =====================================================================
# プロパティエディタのタブ切り替え
# =====================================================================
PROPERTIES_TAB_LABELS = {
    'TOOL': "ツール", 'RENDER': "レンダー", 'OUTPUT': "出力",
    'VIEW_LAYER': "ビューレイヤー", 'SCENE': "シーン", 'WORLD': "ワールド",
    'OBJECT': "オブジェクト", 'MODIFIER': "モディファイアー", 'PARTICLES': "パーティクル",
    'PHYSICS': "物理演算", 'OBJECT_CONSTRAINT': "オブジェクト制約", 'DATA': "オブジェクトデータ",
    'BONE': "ボーン", 'BONE_CONSTRAINT': "ボーン制約", 'MATERIAL': "マテリアル", 'TEXTURE': "テクスチャ",
}


def _capture_properties_tab(pointer, prop):
    try:
        if pointer.bl_rna.identifier != 'SpaceProperties' or prop.identifier != "context":
            return None, None
        tab_id = getattr(pointer, "context")
    except Exception:
        return None, None
    return PROPERTIES_TAB_LABELS.get(tab_id, tab_id), tab_id


def _find_properties_area(context):
    screens = []
    window = getattr(context, "window", None)
    if window is not None and window.screen is not None:
        screens.append(window.screen)
    for w in context.window_manager.windows:
        if w.screen is not None and w.screen not in screens:
            screens.append(w.screen)
    for screen in screens:
        for area in screen.areas:
            if area.type == 'PROPERTIES':
                return area
    return None


class PIE_OT_set_properties_tab(bpy.types.Operator):
    bl_idname = PROPERTIES_TAB_SET_IDNAME
    bl_label = "プロパティタブを切り替え"

    tab: bpy.props.StringProperty()

    def execute(self, context):
        area = _find_properties_area(context)
        if area is None:
            self.report({'WARNING'}, "プロパティエディタが画面に表示されていません")
            return {'CANCELLED'}
        space = area.spaces.active
        try:
            space.context = self.tab
        except TypeError:
            self.report({'WARNING'}, f"「{self.tab}」はこのオブジェクトでは使用できないタブです")
            return {'CANCELLED'}
        return {'FINISHED'}


# =====================================================================
# プリファレンス画面のセクション(左メニュー)切り替え
#   プロパティタブと同じく、プリファレンス左メニューの項目を右クリック
#   「カスタムパイメニューに追加」で登録できるようにする。
#   ボタンの実体は Preferences.active_section の enum だが、通常の
#   data_path 解決(_resolve_context_data_path)では拾えないため専用扱いにする
# =====================================================================
PREFERENCES_SECTION_LABELS = {
    'INTERFACE': "インターフェース", 'VIEWPORT': "ビューポート", 'LIGHTS': "ライト",
    'EDITING': "編集", 'ANIMATION': "アニメーション", 'EXTENSIONS': "拡張機能を取得",
    'ADDONS': "アドオン", 'ASSETS': "アセットライブラリ", 'THEMES': "テーマ",
    'INPUT': "入力", 'NAVIGATION': "視点の操作", 'KEYMAP': "キーマップ",
    'SYSTEM': "システム", 'SAVE_LOAD': "セーブ&ロード", 'FILE_PATHS': "ファイルパス",
    'DEVELOPER_TOOLS': "開発者ツール", 'EXPERIMENTAL': "実験的",
}


def _capture_preferences_section(pointer, prop):
    try:
        if pointer.bl_rna.identifier != 'Preferences' or prop.identifier != "active_section":
            return None, None
        section_id = getattr(pointer, "active_section")
    except Exception:
        return None, None
    label = PREFERENCES_SECTION_LABELS.get(section_id)
    if label is None:
        try:
            label = prop.enum_items[section_id].name
        except Exception:
            label = section_id
    return label, section_id


def _find_preferences_area(context):
    for w in context.window_manager.windows:
        if w.screen is None:
            continue
        for area in w.screen.areas:
            if area.type == 'PREFERENCES':
                return area
    return None


class PIE_OT_set_preferences_section(bpy.types.Operator):
    bl_idname = PREFERENCES_SECTION_SET_IDNAME
    bl_label = "プリファレンスのセクションを切り替え"
    bl_description = "プリファレンス画面を開いて、指定のセクション(左メニュー)に切り替えます"

    section: bpy.props.StringProperty()

    def execute(self, context):
        # プリファレンスが開いていなければ開いてから切り替える
        # (「アドオンを開く」のような使い方を想定)
        if _find_preferences_area(context) is None:
            bpy.ops.screen.userpref_show('INVOKE_DEFAULT')
        try:
            context.preferences.active_section = self.section
        except TypeError:
            self.report({'WARNING'}, f"「{self.section}」は使用できないセクションです")
            return {'CANCELLED'}
        return {'FINISHED'}


# =====================================================================
# 右クリックメニュー「カスタムパイメニューに追加 / 直前のパイ項目を合わせる」
# =====================================================================
def _capture_button_info(context):
    op = getattr(context, "button_operator", None)
    if op is not None:
        idname = _operator_identifier_to_idname(op.bl_rna.identifier)
        label = op.bl_rna.name
        icon = ""
        kwargs = []
        specific_label = None

        for prop in op.bl_rna.properties:
            ident = prop.identifier
            if ident == "rna_type" or prop.is_readonly:
                continue
            if prop.type in ('POINTER', 'COLLECTION'):
                continue

            is_array = getattr(prop, "is_array", False)
            try:
                value = getattr(op, ident)
                if is_array:
                    value = tuple(value)
            except Exception:
                continue

            is_set = False
            try:
                is_set = op.is_property_set(ident)
            except Exception:
                pass

            if not is_set:
                try:
                    default = prop.default_array if is_array else prop.default
                    if is_array:
                        default = tuple(default)
                    if default is not None and value == default:
                        continue
                except Exception:
                    continue

            kwargs.append(f"{ident}={value!r}")

            if prop.type == 'ENUM' and isinstance(value, str):
                try:
                    enum_item = prop.enum_items.get(value)
                    if enum_item is not None:
                        if enum_item.name:
                            specific_label = enum_item.name
                        if enum_item.icon and enum_item.icon != 'NONE':
                            icon = enum_item.icon
                except Exception:
                    pass

        if idname == "object.modifier_add":
            try:
                mod_type = getattr(op, "type", None)
                if mod_type:
                    if f"type={mod_type!r}" not in kwargs:
                        kwargs.append(f"type={mod_type!r}")
                    mod_label, mod_icon = resolve_modifier_type_info(mod_type)
                    if mod_label:
                        specific_label = mod_label
                    if mod_icon:
                        icon = mod_icon
            except Exception:
                pass
        elif idname == "object.modifier_add_node_group":
            try:
                rel_id = getattr(op, "relative_asset_identifier", "")
                if rel_id and f"relative_asset_identifier={rel_id!r}" not in kwargs:
                    kwargs.append(f"relative_asset_identifier={rel_id!r}")
                asset_label = extract_node_group_asset_label(rel_id)
                if asset_label:
                    specific_label = asset_label
                    if not icon:
                        icon = "NODETREE"
            except Exception:
                pass

        if specific_label:
            label = specific_label

        return label, icon, idname, ", ".join(kwargs)

    prop = getattr(context, "button_prop", None)
    pointer = getattr(context, "button_pointer", None)
    if prop is not None and pointer is not None:
        tab_label, tab_id = _capture_properties_tab(pointer, prop)
        if tab_id:
            return tab_label, "", PROPERTIES_TAB_SET_IDNAME, f"tab={tab_id!r}"

        section_label, section_id = _capture_preferences_section(pointer, prop)
        if section_id:
            return section_label, "", PREFERENCES_SECTION_SET_IDNAME, f"section={section_id!r}"

        label = prop.name
        view3d_path = _resolve_view3d_data_path(pointer, prop)
        preferences_path = _resolve_preferences_data_path(pointer, prop)
        data_path = view3d_path or preferences_path or _resolve_context_data_path(pointer, prop)
        # 配列(色・ベクトル等)や複数選択enumは、単一値のcontext_set_*では
        # 再現できないため拾わない(壊れた項目を作らない)
        if data_path and not getattr(prop, "is_array", False):
            try:
                current_value = getattr(pointer, prop.identifier)
            except Exception:
                current_value = None
            if prop.type == 'BOOLEAN':
                if view3d_path or preferences_path:
                    return label, "", TOGGLE_PROPS_IDNAME, f"data_paths={data_path!r}"
                return label, "", "wm.context_toggle", f"data_path={data_path!r}"
            if preferences_path and prop.type in ('ENUM', 'INT', 'FLOAT', 'STRING'):
                # 同じ設定の別値を複数登録しても見分けられるよう、値を名前に付ける
                value_label = current_value
                if prop.type == 'ENUM':
                    try:
                        value_label = prop.enum_items[current_value].name
                    except Exception:
                        pass
                label = f"{label}: {value_label}"
            if preferences_path and prop.type in ('ENUM', 'INT', 'FLOAT', 'STRING'):
                if prop.type == 'ENUM' and getattr(prop, "is_enum_flag", False):
                    return None, "", None, ""
                value_repr = repr(current_value)
                return (label, "", PREFERENCES_VALUE_SET_IDNAME,
                        f"data_path={data_path!r}, value={value_repr!r}")
            if prop.type == 'ENUM' and not getattr(prop, "is_enum_flag", False):
                return label, "", "wm.context_set_enum", f"data_path={data_path!r}, value={current_value!r}"
            if prop.type == 'INT':
                return label, "", "wm.context_set_int", f"data_path={data_path!r}, value={current_value!r}"
            if prop.type == 'FLOAT':
                return label, "", "wm.context_set_float", f"data_path={data_path!r}, value={current_value!r}"

    return None, "", None, ""


def _open_preferences_editor(context):
    """プリファレンスを開き、Custom Pie Menuの編集画面(今の編集メニュー)を出す"""
    bpy.ops.screen.userpref_show('INVOKE_DEFAULT')
    try:
        context.preferences.active_section = 'ADDONS'
        # addon_expandはトグルなので、展開済みだと閉じてしまう。
        # addon_showは検索で絞って必ず展開する
        bpy.ops.preferences.addon_show(module=__name__)
    except Exception:
        pass


class PIE_OT_open_editor(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.open_editor"
    bl_label = "パイメニューを開く"
    bl_description = "プリファレンスを開いて、編集中のパイメニューの編集画面を表示します"

    target_mode: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})

    def execute(self, context):
        # 右クリックした場所の専用メニューがあれば、それを開く。
        # アウトライナー等専用メニューが無い場所では、今開いている編集メニューのまま
        if self.target_mode and self.target_mode != COMMON_TARGET:
            prefs = context.preferences.addons[__name__].preferences
            prefs.edit_target = self.target_mode
        _open_preferences_editor(context)
        return {'FINISHED'}


class PIE_OT_add_from_context(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.add_from_context"
    bl_label = "カスタムパイメニューに追加"
    bl_description = "このボタンの操作をカスタムパイメニューに追加します"

    captured_label: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})
    captured_icon: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})
    captured_idname: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})
    captured_props: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})
    target_mode: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})

    def execute(self, context):
        prefs = context.preferences.addons[__name__].preferences
        # 右クリックした場所の専用メニューへ追加する。
        # 専用メニューが無い場所では、今開いている編集メニューへ追加する
        if self.target_mode and self.target_mode != COMMON_TARGET:
            prefs.edit_target = self.target_mode

        if self.captured_idname:
            label = self.captured_label
            icon = self.captured_icon
            idname = self.captured_idname
            props_str = self.captured_props
        else:
            label, icon, idname, props_str = _capture_button_info(context)

        if not idname:
            self.report({'WARNING'}, "この項目は自動取得できませんでした。手動でPreferences画面から追加してください")
            return {'CANCELLED'}

        items = get_edit_items(prefs, create=True)
        if items is None:
            self.report({'WARNING'}, "追加先のメニューを取得できませんでした")
            return {'CANCELLED'}

        if len(items) == 0:
            for _ in range(MAX_ITEMS_PER_PIE):
                items.add()

        # プリファレンス画面で選択中の方向が空いていれば、そこへ入れる
        if 0 <= prefs.active_index < len(items) and (not items[prefs.active_index].idname
             or items[prefs.active_index].idname == DISABLED_IDNAME):
            idx = prefs.active_index
        else:
            idx = find_empty_slot(items)
        if idx is None:
            # 8方向すべて埋まっている場合は、追加しようとしていた項目を
            # コピーした状態で、このメニューの編集画面を開く。
            # 空きを作ってから Ctrl+V で貼り付けられる
            prefs.clipboard_item = json.dumps({
                "label": label or "新しい項目", "icon": icon or "",
                "idname": idname, "props": props_str, "cycle_index": 0,
                "from_menu": edit_target_label(prefs),
                "from_direction": "",
            }, ensure_ascii=False)
            _open_preferences_editor(context)
            self.report(
                {'WARNING'},
                f"「{edit_target_label(prefs)}」メニューは8方向すべて埋まっています。"
                "項目はコピー済みなので、空きを作って Ctrl+V で貼り付けてください",
            )
            return {'CANCELLED'}

        _push_edit_undo(prefs)
        item = items[idx]
        item.label = label or "新しい項目"
        item.icon = icon or ""
        item.idname = idname
        item.props = props_str
        item.cycle_index = 0
        prefs.active_index = idx
        save_backup(prefs)

        self.report({'INFO'}, f"「{item.label}」を「{edit_target_label(prefs)}」メニューに追加しました")
        _redraw_preferences(context)
        return {'FINISHED'}


def draw_button_context_menu(self, context):
    btn_op = getattr(context, "button_operator", None)
    if btn_op is not None and getattr(btn_op, "bl_rna", None):
        if btn_op.bl_rna.identifier.startswith("PIE_OT_") or btn_op.bl_rna.identifier.startswith("pie_menu_prefs"):
            return

    label, icon, idname, props_str = _capture_button_info(context)
    if not idname:
        return

    layout = self.layout
    layout.separator()

    bool_path = _capture_view3d_bool_path(context) or ""

    target_mode = resolve_active_mode_id(context, ignore_region=True)
    op_add = layout.operator("pie_menu_prefs.add_from_context", icon='MESH_CIRCLE')
    op_add.captured_label = label or ""
    op_add.captured_icon = icon or ""
    op_add.captured_idname = idname
    op_add.captured_props = props_str or ""
    op_add.target_mode = target_mode

    op_open = layout.operator("pie_menu_prefs.open_editor", text="パイメニューを開く", icon='MESH_CIRCLE')
    op_open.target_mode = target_mode

    op_merge = layout.operator("pie_menu_prefs.merge_into_active", text="直前のパイ項目を合わせる", icon='DUPLICATE')
    op_merge.captured_label = label or ""
    op_merge.captured_icon = icon or ""
    op_merge.captured_idname = idname
    op_merge.captured_props = props_str or ""
    op_merge.captured_bool_path = bool_path


# =====================================================================
# アドオン設定画面
# =====================================================================
def _on_edit_target_changed(self, context):
    self.active_index = -1
    self.key_scan_results.clear()
    self.key_scan_status = ""
    if self.edit_target != SHARED_TARGET:
        self.scan_mode = self.edit_target


# =====================================================================
# アンインストール
#   拡張機能(blender_manifest.toml付き)のアンインストールは、Blenderの標準UIでは
#   アドオン一覧の項目右端の「▼」メニューの中にしか無く、展開した詳細欄には出ない
#   (従来形式のアドオンだけ、詳細欄にアンインストールが出る)。
#   他のアドオンと同じ感覚で押せるよう、この設定画面の上部にも同じ機能のボタンを置く。
# =====================================================================
def find_self_extension():
    """自分自身を入れている拡張機能リポジトリを探して (repo_index, pkg_id) を返す。
    拡張機能として入っていない(従来形式)場合は None
    """
    package = __package__ or ""
    parts = package.split(".")
    if len(parts) != 3 or parts[0] != "bl_ext":
        return None
    repo_module, pkg_id = parts[1], parts[2]
    try:
        repos = bpy.context.preferences.extensions.repos
        for index, repo in enumerate(repos):
            if repo.module == repo_module:
                return index, pkg_id
    except Exception:
        pass
    return None


class PIE_OT_uninstall_self(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.uninstall_self"
    bl_label = "アンインストール"
    bl_description = (
        "このアドオン(Custom Pie Menu)をアンインストールします。"
        "設定は自動バックアップに保存されます"
    )

    def invoke(self, context, event):
        if find_self_extension() is None:
            self.report({'WARNING'}, "拡張機能として入っていないため、標準のアドオン一覧からアンインストールしてください")
            return {'CANCELLED'}
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        found = find_self_extension()
        if found is None:
            return {'CANCELLED'}
        repo_index, pkg_id = found
        try:
            bpy.ops.extensions.package_uninstall('INVOKE_DEFAULT', repo_index=repo_index, pkg_id=pkg_id)
        except Exception as e:
            self.report({'ERROR'}, f"アンインストールできませんでした: {e}")
            return {'CANCELLED'}
        return {'FINISHED'}


class CustomPieMenuPreferences(bpy.types.AddonPreferences):
    bl_idname = __name__

    pie_items: bpy.props.CollectionProperty(type=PIE_MenuItem)
    shared_items: bpy.props.CollectionProperty(type=PIE_MenuItem)
    mode_menus: bpy.props.CollectionProperty(type=PIE_ModeMenu)
    active_index: bpy.props.IntProperty(default=-1)
    # コピーした項目(JSON)。別の編集メニューへ貼り付けるために保持する
    clipboard_item: bpy.props.StringProperty(default="")

    edit_target: bpy.props.EnumProperty(
        name="編集するメニュー",
        items=EDIT_TARGET_ITEMS,
        default=COMMON_TARGET,
        update=_on_edit_target_changed,
    )

    scan_mode: bpy.props.EnumProperty(
        name="モード",
        items=SCAN_MODE_ITEMS,
        default='OBJECT',
    )
    key_label_mode: bpy.props.EnumProperty(
        name="表記",
        items=[('KEY', "キー名表記", "「Gキー」のようにキー名で表示"),
               ('SYSTEM', "システム名表記", "今のモードで割り当てられている操作名で表示")],
        default='KEY',
    )
    key_scan_results: bpy.props.CollectionProperty(type=PIE_KeyLookupResult)
    key_scan_status: bpy.props.StringProperty(default="")
    # 初回に設定を引き継いだ場合の引き継ぎ元(表示用)
    restored_from: bpy.props.StringProperty(default="")

    def draw(self, context):
        layout = self.layout
        if find_self_extension() is not None:
            top = layout.row()
            top.alignment = 'RIGHT'
            top.operator("pie_menu_prefs.uninstall_self", text="アンインストール", icon='TRASH')
        layout.label(
            text="Qキーで開きます(どのエディターでも。専用メニューが無い場所では「サブメニュー」が出ます)",
            icon='INFO',
        )
        if self.restored_from:
            layout.label(text=f"設定の引き継ぎ元: {self.restored_from}", icon='CHECKMARK')
        legacy_names = find_enabled_legacy_addons()
        if legacy_names:
            warn = layout.box()
            warn.alert = True
            warn.label(text="旧バージョンが有効なままです: " + ", ".join(legacy_names), icon='ERROR')
            warn.label(text="同じ機能が重なって競合するため、設定を引き継いだあと旧バージョンを無効化してください")

        box = layout.box()
        box.label(text="パイメニューの項目編集(マスを選んで編集)")
        box.prop(self, "edit_target")

        owner, prop_name = get_edit_owner(self)
        if owner is None:
            box.label(text="モード別メニューが未初期化です。アドオンを一度オフ→オンにしてください", icon='ERROR')
            return
        items = getattr(owner, prop_name)

        if self.edit_target == SHARED_TARGET:
            box.label(text="全モード共通。専用メニューが空きの方向だけを埋めます", icon='INFO')
        elif self.edit_target != COMMON_TARGET:
            if len(items) == 0:
                box.label(text="このモードは専用設定がないため、サブメニュー+キーボードメニューが使われます", icon='INFO')
                box.operator("pie_menu_prefs.copy_from_common", icon='DUPLICATE')
            else:
                box.label(text="専用メニューを使用中", icon='CHECKMARK')

        # 3x3グリッド(真ん中は選択方向の矢印、未選択なら●)
        # 専用設定が無いモードでは、共通メニューの内容を薄く表示する
        ensure_full_slots(items)
        grid_items = items
        grid_enabled = True
        if len(items) == 0:
            grid_items = self.pie_items
            grid_enabled = False
        grid = box.column(align=True)
        for grid_row in GRID_ORDER:
            row = grid.row(align=True)
            for slot_index in grid_row:
                cell = row.column(align=True)
                if slot_index is None:
                    # 真ん中: 選択中の方向の矢印(未選択なら●)。
                    # 選択項目ではないので、ボタンではなく暗い背景の表示だけにする
                    if 0 <= self.active_index < MAX_ITEMS_PER_PIE and grid_enabled:
                        center_text = DIRECTION_ARROWS[self.active_index]
                    else:
                        center_text = "●"
                    # embossなしで暗い背景に矢印だけ表示する(押すと選択解除)
                    cell.scale_y = 2.4
                    center_op = cell.operator(
                        "pie_menu_prefs.select_slot", text=center_text, emboss=False)
                    center_op.index = -1
                    continue
                item = grid_items[slot_index] if slot_index < len(grid_items) else None
                is_disabled = item is not None and item.idname == DISABLED_IDNAME
                is_empty = item is None or not item.idname or is_disabled
                text = "ーーー" if is_empty else item.label
                cell_icon = 'NONE'
                if not is_empty and item.idname == PRESS_KEY_IDNAME:
                    parsed = parse_props_string(item.props)
                    text, cell_icon = _press_key_display(
                        parsed.get("key", ""), parsed.get("shift", False),
                        parsed.get("ctrl", False), parsed.get("alt", False),
                        parsed.get("oskey", False))
                    cell_icon = cell_icon or 'NONE'
                if is_empty and self.edit_target != SHARED_TARGET:
                    shared = self.shared_items
                    if slot_index < len(shared) and shared[slot_index].idname:
                        s_item = shared[slot_index]
                        text = s_item.label or s_item.idname
                        if s_item.idname == PRESS_KEY_IDNAME:
                            parsed = parse_props_string(s_item.props)
                            text, cell_icon = _press_key_display(
                                parsed.get("key", ""), parsed.get("shift", False),
                                parsed.get("ctrl", False), parsed.get("alt", False),
                                parsed.get("oskey", False))
                            cell_icon = cell_icon or 'NONE'
                        if is_disabled:
                            text = _strikethrough(text)
                if len(text) > 18:
                    text = text[:17] + "…"
                cell.enabled = grid_enabled
                cell.scale_y = 2.4
                if is_empty:
                    # 空きマスは「ーーー」表示で、ボタンの灰色と背景の黒の
                    # 中間の明るさに落とす(active=Falseは押せるまま暗くなる)
                    cell.active = False
                selected = grid_enabled and self.active_index == slot_index
                # 方向はマスの位置で分かるので、項目名だけ表示する
                op = cell.operator(
                    "pie_menu_prefs.select_slot",
                    text=text,
                    icon=cell_icon,
                    depress=selected,
                )
                op.index = slot_index
        controls = box.row(align=True)
        controls.operator("pie_menu_prefs.item_add", text="項目を追加", icon='ADD')
        controls.operator("pie_menu_prefs.item_remove", text="項目を削除", icon='REMOVE')
        controls.operator("pie_menu_prefs.item_move", text="時計周りへ", icon='LOOP_FORWARDS').direction = 'DOWN'
        controls.operator("pie_menu_prefs.item_move", text="反時計回りへ", icon='LOOP_BACK').direction = 'UP'
        copy_row = box.row(align=True)
        copy_row.operator("pie_menu_prefs.item_copy", text="項目をコピー", icon='COPYDOWN')
        paste_cell = copy_row.row(align=True)
        paste_cell.enabled = bool(self.clipboard_item)
        paste_cell.operator("pie_menu_prefs.item_paste", text="項目を貼り付け", icon='PASTEDOWN')
        box.label(text="マスを選んで Ctrl+C コピー / Ctrl+X 切り取り / Ctrl+V 貼り付け、Backspace / Delete で削除、Ctrl+Z でアンドゥできます", icon='INFO')
        drag_row = box.row()
        drag_row.scale_y = 1.4
        drag_row.operator("pie_menu_prefs.drag_arrange",
                          text="ドラッグで並べ替え(ボタンを掴んで移動)", icon='HAND')
        has_default = self.edit_target == COMMON_TARGET or bool(default_pie_items(self.edit_target))
        box.operator(
            "pie_menu_prefs.reset_defaults",
            text="デフォルトに戻す" if has_default else "専用設定をクリア(サブメニュー+キーボードを使う)",
            icon='FILE_REFRESH',
        )

        share_row = box.row(align=True)
        share_row.operator("pie_menu_prefs.export_settings", text="設定を書き出す", icon='EXPORT')
        share_row.operator("pie_menu_prefs.import_settings", text="設定を読み込む", icon='IMPORT')

        if not (0 <= self.active_index < len(items)):
            layout.label(text="方向のマスを選ぶと、その項目を編集できます", icon='INFO')
            return
        item = items[self.active_index]

        item_box = layout.box()
        item_box.label(text=f"編集中: {edit_target_label(self)} / {direction_label(self.active_index)}")
        if self.edit_target != SHARED_TARGET:
            shared = self.shared_items
            has_shared = (self.active_index < len(shared)
                          and bool(shared[self.active_index].idname))
            if has_shared and (not item.idname or item.idname == DISABLED_IDNAME):
                item_box.operator(
                    "pie_menu_prefs.toggle_disabled",
                    text="キーボードメニューの項目を無効化",
                    icon='CHECKBOX_HLT' if item.idname == DISABLED_IDNAME else 'CHECKBOX_DEHLT',
                    depress=(item.idname == DISABLED_IDNAME),
                )
        item_box.prop(item, "label")
        item_box.prop(item, "icon")
        if item.idname in MERGED_IDNAMES:
            mode_row = item_box.row(align=True)
            mode_row.label(text="まとめ方:")
            for mode_key, mode_text, mode_idname in (
                ('CYCLE', "サイクル(押すたびに次へ)", CYCLE_ITEMS_IDNAME),
                ('ALL', "一括(登録順にすべて実行)", RUN_ALL_ITEMS_IDNAME),
            ):
                mode_op = _add_pie_operator(mode_row, SET_MERGE_MODE_IDNAME, mode_text, 'NONE',
                                            depress=(item.idname == mode_idname))
                mode_op.mode = mode_key
        if item.idname == PRESS_KEY_IDNAME:
            parsed = parse_props_string(item.props)
            mode_row = item_box.row(align=True)
            mode_row.label(text="表記:")
            for mode_key, mode_text in (('KEY', "キー名表記"), ('SYSTEM', "システム名表記")):
                mode_op = _add_pie_operator(
                    mode_row, "pie_menu_prefs.set_key_label_mode", mode_text, 'NONE',
                    depress=(parsed.get("label_mode", "KEY") == mode_key))
                mode_op.mode = mode_key
        item_box.prop(item, "idname")
        item_box.prop(item, "props")

        key_box = item_box.box()
        row = key_box.row(align=True)
        row.prop(self, "scan_mode")
        row.operator("pie_menu_prefs.key_scan")
        key_box.operator("pie_menu_prefs.key_register", icon='EVENT_G')
        if self.key_scan_status:
            key_box.label(text=self.key_scan_status)
        for idx, r in enumerate(self.key_scan_results):
            row = key_box.row()
            row.label(text=f"[{r.keymap_name}] {r.label}  ({r.idname})")
            row.operator("pie_menu_prefs.key_scan_apply", text="適用").index = idx


# =====================================================================
# パイメニュー本体
# =====================================================================
def _add_pie_operator(layout_elem, idname, text, icon, depress=False, alert=False):
    layout_elem.alert = alert
    attempts = []
    for use_icon in (True, False):
        for use_depress in ((True, False) if depress else (False,)):
            kwargs = {"text": text}
            if use_icon:
                kwargs["icon"] = icon
            if use_depress:
                kwargs["depress"] = True
            attempts.append(kwargs)

    last_error = None
    for kwargs in attempts:
        try:
            return layout_elem.operator(idname, **kwargs)
        except TypeError as e:
            last_error = e
    raise last_error


# Qを押した瞬間に決めたメニュー識別子。
# パイの描画中は context.region がポップアップ用の一時領域になり得るため、
# カーソル位置の判定は押した瞬間(PIE_OT_open_pie.invoke)に行って、ここに保存しておく。
_invoked_mode_id = None


class PIE_OT_open_pie(bpy.types.Operator):
    bl_idname = "pie_menu_prefs.open_pie"
    bl_label = "Quick Pie を開く"
    bl_description = "カーソル位置に応じたカスタムパイメニューを開きます"

    @classmethod
    def poll(cls, context):
        # テキストエディター/コンソールの本文ではQを文字入力として使う
        # (ヘッダー等の上では共通メニューを開けるよう、メイン領域だけ除外する)
        area = getattr(context, "area", None)
        region = getattr(context, "region", None)
        if area is not None and area.type in ('TEXT_EDITOR', 'CONSOLE'):
            if region is None or region.type == 'WINDOW':
                return False
        return True

    def invoke(self, context, event):
        global _invoked_mode_id
        _invoked_mode_id = resolve_active_mode_id(context)
        bpy.ops.wm.call_menu_pie('INVOKE_DEFAULT', name=CUSTOM_MT_quick_pie.bl_idname)
        return {'FINISHED'}


class CUSTOM_MT_quick_pie(bpy.types.Menu):
    bl_idname = "VIEW3D_MT_quick_pie"
    bl_label = "Quick Pie"

    def draw(self, context):
        layout = self.layout
        pie = layout.menu_pie()
        prefs = context.preferences.addons[__name__].preferences
        mode_id = _invoked_mode_id if _invoked_mode_id else resolve_active_mode_id(context)
        items = resolve_pie_items(prefs, mode_id)

        for storage_idx in CALL_ORDER_INDICES:
            item = items[storage_idx] if storage_idx < len(items) else None
            if item is None or not item.idname:
                pie.separator()
                continue

            # 合わせた項目は、他のメニューと全く同じ「1つの通常のボタン」として表示し、
            # 選択するたびに次回表示される中身(cycle_index)が順番に入れ替わる
            if item.idname == CYCLE_ITEMS_IDNAME:
                steps = get_cycle_steps(item.props)
                if not steps:
                    pie.separator()
                    continue

                current_idx = item.cycle_index % len(steps)
                s_label, s_icon, _s_idname, _s_props = steps[current_idx]
                # 表示名を付けた項目は、その名前で表示する。
                # / で仕切ってあれば、現在の順番の部分だけを表示する
                disp_text = cycle_display_label(item.label, current_idx, s_label)
                # 循環項目は、中身が入れ替わっても常に同じ循環アイコン(item.icon)で表示する
                disp_icon = item.icon if item.icon else (s_icon if s_icon else CYCLE_ICON)

                op = _add_pie_operator(pie, CYCLE_ITEMS_IDNAME, disp_text, disp_icon, depress=False)
                op.steps_data = item.props
                op.slot_index = storage_idx
                op.mode_id = mode_id
                continue

            if item.idname == RUN_ALL_ITEMS_IDNAME:
                steps = get_cycle_steps(item.props)
                if not steps:
                    pie.separator()
                    continue
                disp_text = item.label if item.label else " / ".join(st[0] for st in steps)
                disp_icon = item.icon if item.icon else RUN_ALL_ICON
                op = _add_pie_operator(pie, RUN_ALL_ITEMS_IDNAME, disp_text, disp_icon, depress=False)
                op.steps_data = item.props
                op.item_label = item.label
                continue

            icon = item.icon if item.icon else 'NONE'
            text = item.label if item.label else item.idname
            if item.idname == PRESS_KEY_IDNAME:
                parsed = parse_props_string(item.props)
                text, key_icon = _press_key_display(
                    parsed.get("key", ""), parsed.get("shift", False),
                    parsed.get("ctrl", False), parsed.get("alt", False),
                    parsed.get("oskey", False))
                # パイ上は四角アイコン+「⌨ キー」の元の表記
                _k = parsed.get("key", "")
                if (len(_k) == 1 and _k.isalnum()) or (_k.startswith('F') and _k[1:].isdigit()):
                    icon = f"EVENT_{_k}"
                    text = "キー"
                if parsed.get("label_mode", "KEY") == 'SYSTEM':
                    match = _resolve_press_key(
                        parsed.get("key", ""), parsed.get("shift", False),
                        parsed.get("ctrl", False), parsed.get("alt", False),
                        parsed.get("oskey", False), mode_id)
                    if match is not None:
                        text = "⌨ " + match[2]

            depress = False
            if item.idname == TOGGLE_PROPS_IDNAME:
                paths_text = parse_props_string(item.props).get("data_paths", "")
                depress = is_group_on(context, paths_text)
            elif item.idname == PROPERTIES_TAB_SET_IDNAME:
                tab_id = parse_props_string(item.props).get("tab", "")
                area = _find_properties_area(context)
                if area is not None:
                    depress = (area.spaces.active.context == tab_id)
            elif item.idname == PREFERENCES_SECTION_SET_IDNAME:
                section_id = parse_props_string(item.props).get("section", "")
                if _find_preferences_area(context) is not None:
                    depress = (context.preferences.active_section == section_id)
            elif item.idname == PREFERENCES_VALUE_SET_IDNAME:
                parsed_props = parse_props_string(item.props)
                try:
                    expected = ast.literal_eval(parsed_props.get("value", ""))
                except Exception:
                    expected = None
                depress = (read_context_path(context, parsed_props.get("data_path", "")) == expected)

            try:
                op = _add_pie_operator(pie, item.idname, text, icon, depress)
            except TypeError:
                pie.label(text=f"⚠ {text} (無効な設定)")
                continue
            except Exception:
                pie.label(text=f"⚠ {text} (オペレーターIDが不正)")
                continue

            for key, value in parse_props_string(item.props).items():
                try:
                    setattr(op, key, value)
                except Exception:
                    pass


# =====================================================================
# 登録
# =====================================================================
classes = (
    PIE_MenuItem,
    PIE_ModeMenu,
    PIE_KeyLookupResult,
    PIE_UL_items,
    PIE_OT_undo_edit,
    PIE_OT_select_slot,
    PIE_OT_item_copy,
    PIE_OT_item_cut,
    PIE_OT_item_paste,
    PIE_OT_drag_arrange,
    PIE_OT_item_add,
    PIE_OT_item_remove,
    PIE_OT_item_move,
    PIE_OT_reset_defaults,
    PIE_OT_copy_from_common,
    PIE_OT_export_settings,
    PIE_OT_import_settings,
    PIE_OT_key_scan,
    PIE_OT_key_scan_apply,
    PIE_OT_press_key,
    PIE_OT_key_register,
    PIE_OT_set_key_label_mode,
    PIE_OT_toggle_disabled,
    PIE_OT_open_editor,
    PIE_OT_add_from_context,
    PIE_OT_toggle_props,
    PIE_OT_set_preferences_value,
    PIE_OT_cycle_items,
    PIE_OT_run_all_items,
    PIE_OT_set_merge_mode,
    PIE_OT_merge_into_active,
    PIE_OT_set_properties_tab,
    PIE_OT_set_preferences_section,
    PIE_OT_open_pie,
    PIE_OT_uninstall_self,
    CustomPieMenuPreferences,
    CUSTOM_MT_quick_pie,
)
addon_keymaps = []


def register():
    # 旧バージョンの設定は、自分のクラスを登録する『前』に読む(同名クラスで上書きされるため)。
    # さらに、登録中にエラーが出ても失われないよう、すぐバックアップへ書き出しておく
    legacy_snapshot = snapshot_legacy_settings()
    if legacy_snapshot is not None:
        try:
            if not os.path.exists(backup_file_path()):
                _write_backup(legacy_snapshot["menus"], source=legacy_snapshot["source"])
        except Exception as e:
            print(f"[Custom Pie Menu] 旧設定のバックアップに失敗: {e}")

    for cls in classes:
        bpy.utils.register_class(cls)

    prefs = bpy.context.preferences.addons[__name__].preferences
    if prefs_is_blank(prefs):
        snapshot = load_backup() or legacy_snapshot
        if snapshot is not None:
            restore_settings(prefs, snapshot)
            print(f"[Custom Pie Menu] 設定を引き継ぎました(引き継ぎ元: {snapshot['source']})")
    if len(prefs.pie_items) == 0:
        fill_default_items(prefs.pie_items)
    ensure_mode_menus(prefs)
    save_backup(prefs)

    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon
    if kc:
        # エディター固有のキーマップ(メイン領域)と、どこでも効くWindow/Screenの両方に登録する。
        # Window/Screenに登録することで、ヘッダー・サイドバー・アウトライナー・
        # プロパティ等の上でもQで開き、そこでは「共通」メニューが出る。
        #
        # ただしWindow/Screenは優先順位が一番低く、ユーザーキーマップ側に
        # Q=お気に入りメニュー(SCREEN_MT_user_menu)がユーザー定義として
        # 残っている環境ではそちらが勝ち、3Dビュー等の専用キーマップがある
        # 場所でしか開かなくなる(設定移行時に起きやすい)。
        # そのため優先順位の高いScreen Editingにも登録し、どの場所でも
        # ユーザー側のWindow割り当てより先に拾えるようにする。
        # テキスト入力中はモーダルハンドラが先に処理し、本文ではpollで除外する。
        keymap_targets = [
            ('Screen Editing', 'EMPTY'),
            ('3D View', 'VIEW_3D'),
            ('Image', 'IMAGE_EDITOR'),
            ('Node Editor', 'NODE_EDITOR'),
            ('Screen', 'EMPTY'),
            ('Window', 'EMPTY'),
        ]
        for km_name, space_type in keymap_targets:
            km = kc.keymaps.new(name=km_name, space_type=space_type)
            kmi = km.keymap_items.new(PIE_OT_open_pie.bl_idname, 'Q', 'PRESS')
            addon_keymaps.append((km, kmi))

        # プリファレンス画面で項目をCtrl+C / Ctrl+Vでコピペする。
        # pollでアドオン画面かつマス選択中(貼り付けはコピー済み)のときだけ
        # 有効にし、テキスト入力中のコピペは入力欄側に任せる。
        km = kc.keymaps.new(name='Preferences', space_type='PREFERENCES')
        kmi = km.keymap_items.new(PIE_OT_item_copy.bl_idname, 'C', 'PRESS', ctrl=True)
        addon_keymaps.append((km, kmi))
        kmi = km.keymap_items.new(PIE_OT_item_cut.bl_idname, 'X', 'PRESS', ctrl=True)
        addon_keymaps.append((km, kmi))
        kmi = km.keymap_items.new(PIE_OT_item_paste.bl_idname, 'V', 'PRESS', ctrl=True)
        addon_keymaps.append((km, kmi))
        kmi = km.keymap_items.new(PIE_OT_undo_edit.bl_idname, 'Z', 'PRESS', ctrl=True)
        addon_keymaps.append((km, kmi))
        for key in ('BACK_SPACE', 'DEL'):
            kmi = km.keymap_items.new(PIE_OT_item_remove.bl_idname, key, 'PRESS')
            addon_keymaps.append((km, kmi))

    if hasattr(bpy.types, "UI_MT_button_context_menu"):
        bpy.types.UI_MT_button_context_menu.append(draw_button_context_menu)
    elif hasattr(bpy.types, "WM_MT_button_context"):
        bpy.types.WM_MT_button_context.append(draw_button_context_menu)


def unregister():
    # 無効化すると設定が消えるので、その前に自動バックアップへ保存しておく
    try:
        save_backup(bpy.context.preferences.addons[__name__].preferences)
    except Exception:
        pass

    if hasattr(bpy.types, "UI_MT_button_context_menu"):
        try:
            bpy.types.UI_MT_button_context_menu.remove(draw_button_context_menu)
        except Exception:
            pass
    if hasattr(bpy.types, "WM_MT_button_context"):
        try:
            bpy.types.WM_MT_button_context.remove(draw_button_context_menu)
        except Exception:
            pass

    for km, kmi in addon_keymaps:
        km.keymap_items.remove(kmi)
    addon_keymaps.clear()

    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()