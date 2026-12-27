# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""虚生桌宠控制面板（v3）。

布局：
- 左侧窄状态列：宠物档案 / 亲密度（独立卡片）/ 健康（独立卡片）；
- 右侧 QTabWidget 固定四个页签：对话 / 道具商店 / 饲养规则 / 外观显示。

职责只有显示、输入转发与本地视图状态；业务逻辑全部在 core。
信息披露：未触发前不展示任何复活相关字样/按钮；亲密度与健康只显示固定的温和引导。
"""
from __future__ import annotations

import copy
import os
import sys

# 允许 python ui/control_panel.py 直接运行
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ui import autonomy as autonomy_mod
from ui import core_adapter
from ui import interface as iface
from ui.labels import (
    ACCESSORY_LABELS,
    APP_NAME,
    EMOTION_LABELS,
    HEADWEAR_LABELS,
    PET_DEFAULT_NAME,
    SKIN_LABELS,
)
from ui.pet_view import PetView
from ui.profile_dialog import ProfileDialog
from ui.confirm_dialog import ConfirmDialog

INTENSITY_ITEMS = (
    ("安静", iface.INTENSITY_QUIET),
    ("适中", iface.INTENSITY_MEDIUM),
    ("高频", iface.INTENSITY_HIGH),
)

SHOP_CATEGORY_FALLBACK = (
    ("health", "健康养生"),
    ("intimacy", "亲密玩具"),
    ("protection", "保命符箓"),
    ("appearance", "外观装扮"),
)

ZOOM_MIN = 80
ZOOM_MAX = 600
ZOOM_DEFAULT = 200

TAB_CHAT = 0
TAB_SHOP = 1
TAB_RULES = 2
TAB_APPEARANCE = 3
CHAT_INPUT_HINT = "Enter 发送 · Ctrl+Enter 换行"

PANEL_STYLE = """
QWidget#ControlPanelRoot { background-color: #F3F2FA; }
QWidget#TabPage { background-color: transparent; }
QFrame#Card, QFrame#SubCard {
    background-color: #FFFFFF;
    border: 1px solid #E7E3F5;
    border-radius: 16px;
}
QFrame#SubCard { border-radius: 13px; }
QFrame#AvatarFrame {
    background-color: qradialgradient(cx:0.5, cy:0.4, radius:0.72, fx:0.5, fy:0.3,
        stop:0 #FBFAFF, stop:0.56 #F2F0FD, stop:1 #E5E0F9);
    border: 1px solid #E6E2F8;
    border-radius: 125px;
}
QLabel#CardTitle { color: #302D4D; font-size: 15px; font-weight: 700; }
QLabel#SectionTitle { color: #302D4D; font-size: 16px; font-weight: 700; }
QLabel#ShelfTitle { color: #5F57C0; font-size: 13px; font-weight: 700; padding: 2px 0px; }
QLabel { color: #3A3658; }
QLabel#Muted { color: #9692AC; font-size: 11px; }
QLabel#GuideLabel {
    color: #6F6994; font-size: 12px; background-color: #F4F2FD;
    border-radius: 8px; padding: 6px 8px;
}
QLabel#SectionLabel { color: #68638A; font-size: 12px; font-weight: 600; }
QLabel#ValueLabel { color: #302D4D; font-size: 13px; font-weight: 600; }
QLabel#ShopItemName { color: #302D4D; font-size: 13px; font-weight: 700; }
QLabel#ShopTag { color: #7A72D8; background-color: #F0EEFC; border-radius: 7px; padding: 1px 6px; font-size: 10px; }
QLabel#ShopPrice { color: #655DC4; font-size: 13px; font-weight: 700; }
QLabel#StoneBalance {
    color: #5F57C0; background-color: #F2F0FE; border: 1px solid #DDD8F4;
    border-radius: 11px; padding: 5px 11px; font-size: 15px; font-weight: 700;
}
QLabel#ShopNotice { color: #6B6596; background-color: #F5F3FD; border-radius: 8px; padding: 6px 9px; font-size: 12px; }
QLabel#ShopNotice[notice_kind="success"] { color: #3F7773; background-color: #EDF7F5; }
QLabel#ShopNotice[notice_kind="error"] { color: #A2505A; background-color: #FFF0F2; }
QLabel#RuleToast { color: #5F57C0; background-color: #EFEDFC; border-radius: 8px; padding: 5px 9px; font-size: 12px; font-weight: 600; }
QLabel#RuleCountChip {
    color: #5F57C0; background-color: #F7F5FE; border: 1px solid #E4E0F4;
    border-radius: 11px; padding: 5px 11px; font-size: 12px; font-weight: 600;
}
QFrame#Divider { background-color: #EEEBF8; max-height: 1px; }
QFrame#ShopItem { background-color: #FBFAFF; border: 1px solid #E8E5F5; border-radius: 12px; }
QPushButton {
    background-color: #FBFAFF;
    border: 1px solid #E4E0F4;
    border-radius: 9px;
    padding: 5px 10px;
    color: #302D4D;
}
QPushButton:hover { background-color: #F0EEFC; }
QPushButton:pressed { background-color: #E7E3FA; }
QPushButton:disabled { color: #B8B5CA; background-color: #F7F6FC; border-color: #EFEDF7; }
QPushButton#PrimaryButton {
    background-color: #7A72D8; border: 1px solid #7A72D8; color: #FFFFFF; font-weight: 700; padding: 6px 16px;
}
QPushButton#PrimaryButton:hover { background-color: #655DC4; }
QPushButton#EllipsisButton {
    background-color: transparent; border: none; color: #7A72D8; font-size: 16px; font-weight: 600; padding: 0px 4px;
}
QPushButton#LinkButton { padding: 4px 7px; font-size: 12px; }
QLineEdit, QComboBox, QPlainTextEdit {
    background-color: #FFFFFF;
    border: 1px solid #E4E0F4;
    border-radius: 9px;
    padding: 4px 8px;
    color: #3A3658;
}
QPlainTextEdit { border-radius: 12px; padding: 7px 9px; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    color: #3A3658;
    border: 1px solid #E4E0F4;
    border-radius: 8px;
    padding: 4px;
    outline: none;
    selection-background-color: #E9E6FC;
    selection-color: #3A3658;
}
QComboBox QAbstractItemView::item {
    min-height: 26px;
    padding: 4px 8px;
    border-radius: 6px;
    color: #3A3658;
}
QComboBox QAbstractItemView::item:hover {
    background-color: #F2F0FE;
    color: #3A3658;
}
QComboBox QAbstractItemView::item:selected {
    background-color: #E9E6FC;
    color: #3A3658;
}
QCheckBox { color: #3A3658; spacing: 6px; }
QCheckBox:disabled { color: #B8B5CA; }
QProgressBar {
    border: none; background-color: #EEECF8; border-radius: 5px; height: 10px; text-align: center; color: transparent;
}
QProgressBar#IntimacyBar::chunk { background-color: #8A82E4; border-radius: 5px; }
QProgressBar#HealthBar::chunk { background-color: #9D9BEC; border-radius: 5px; }
QToolTip { background-color: #FBFAFF; color: #302D4D; border: 1px solid #E4E0F4; padding: 4px; }
QScrollArea { background-color: transparent; border: none; }
QScrollArea > QWidget > QWidget { background-color: transparent; }
QTabWidget::pane {
    border: 1px solid #E7E3F5; border-radius: 16px; background-color: #FFFFFF; top: -1px;
}
/* 四个页签整体右移 16px（= 面板 16px 圆角半径）：首个页签不再压在面板圆角上，
   选中页签的左下角正好落在面板直边上，与白色面板无缝贴合。 */
QTabWidget#MainTabs::tab-bar { left: 16px; }
QTabBar::tab {
    background-color: #EEECF8; color: #68638A; padding: 9px 16px; margin-right: 4px;
    border-top-left-radius: 10px; border-top-right-radius: 10px; border: 1px solid #E7E3F5;
    border-bottom: none; font-size: 13px;
}
QTabBar::tab:selected { background-color: #FFFFFF; color: #5D54C0; font-weight: 700; border-bottom: 2px solid #FFFFFF; }
QTabBar::tab:hover:!selected { background-color: #F5F3FD; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 2px; }
QScrollBar::handle:vertical { background: #DDD9F0; border-radius: 4px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
"""

RULE_STYLES = {
    "locked": (
        "QLabel { color: #B8B5CA; background-color: #FBFAFF; border: 1px solid #EEECF8;"
        " border-radius: 10px; padding: 7px 12px; }"
    ),
    "unlocked": (
        "QLabel { color: #3A3658; background-color: #FBFAFF; border: 1px solid #E8E5F5;"
        " border-radius: 10px; padding: 7px 12px; }"
    ),
    "new": (
        "QLabel { color: #5F57C0; background-color: #EFEDFC; border: 1px solid #DCD7F6;"
        " border-radius: 10px; padding: 7px 12px; font-weight: 700; }"
    ),
}


class ChatInput(QPlainTextEdit):
    """多行聊天输入框：Enter 发送，Ctrl+Enter 换行（Shift+Enter 也换行）。"""

    submitted = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPlaceholderText("和伙伴说点什么…（Enter 发送，Ctrl+Enter 换行）")
        self.setFixedHeight(82)
        self.setTabChangesFocus(True)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            modifiers = event.modifiers()
            if modifiers & Qt.KeyboardModifier.ControlModifier:
                self.insertPlainText("\n")
            elif modifiers & Qt.KeyboardModifier.ShiftModifier:
                self.insertPlainText("\n")
            else:
                self.submitted.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class ControlPanel(QWidget):
    """虚生桌宠控制面板；关闭只隐藏，不影响主程序运行。"""

    CARD_TITLES = ("宠物档案", "亲密度", "健康")
    TAB_TITLES = ("对话", "道具商店", "饲养规则", "外观显示")
    TRAJECTORY_PREVIEW = ProfileDialog.TRAJECTORY_PREVIEW
    TAB_COUNT = 4

    DEFAULT_UI_STATE = copy.deepcopy(core_adapter.DEFAULT_UI_STATE)

    def __init__(
        self,
        pet_input,
        get_skin_list,
        set_skin,
        on_toggle_visible=None,
        on_zoom_in=None,
        on_zoom_out=None,
        on_zoom_reset=None,
        on_reset_position=None,
        on_show=None,
        on_hide=None,
        initial_skin="",
        get_form=None,
        set_form=None,
        parent=None,
        get_ui_state=None,
        get_pet_size=None,
        on_zoom_set=None,
        pet_name=PET_DEFAULT_NAME,
        get_llm_state=None,
        on_llm_toggle=None,
        on_voice_start=None,
        on_voice_stop=None,
        on_behavior_mode=None,
        on_voice_reply=None,
        on_voice_profile=None,
        on_guide=None,
    ):
        super().__init__(parent)
        self._pet_input = pet_input
        self._get_skin_list = get_skin_list
        self._set_skin = set_skin
        self._get_form = get_form
        self._set_form = set_form
        self._on_toggle_visible = on_toggle_visible
        self._on_zoom_in = on_zoom_in
        self._on_zoom_out = on_zoom_out
        self._on_zoom_reset = on_zoom_reset
        self._on_reset_position = on_reset_position
        self._on_show = on_show
        self._on_hide = on_hide
        self._get_ui_state = get_ui_state
        self._get_pet_size = get_pet_size
        self._on_zoom_set = on_zoom_set
        self._pet_name = str(pet_name or PET_DEFAULT_NAME)
        self._get_llm_state = get_llm_state
        self._on_llm_toggle = on_llm_toggle
        self._on_voice_start = on_voice_start
        self._on_voice_stop = on_voice_stop
        self._on_behavior_mode = on_behavior_mode
        self._on_voice_reply = on_voice_reply
        self._on_voice_profile = on_voice_profile
        self._on_guide = on_guide
        self._voice_reply_on = False
        self._syncing_voice = False
        self._voice_hotkey = "F8"
        self._voice_available_state = True

        self._last_skin = initial_skin or ""
        self._last_emotion = None
        self._ui_state = copy.deepcopy(self.DEFAULT_UI_STATE)
        self._syncing_zoom = False
        self._last_zoom_value = ZOOM_DEFAULT
        self._syncing_intensity = False
        self._syncing_mode = False
        self._syncing_keymouse = False
        self._syncing_form = False

        self._records_payload: dict | None = None
        self._rule_ids: tuple[str, ...] = ()
        self._rules_by_id: dict[str, dict] = {}
        self._rules_payload: tuple | None = None
        self._rule_labels: dict[str, QLabel] = {}
        self._known_unlocked: set[str] | None = None
        self._highlight_rule_ids: set[str] = set()
        self._rule_highlight_timer = QTimer(self)
        self._rule_highlight_timer.setSingleShot(True)
        self._rule_highlight_timer.timeout.connect(self._clear_rule_highlights)
        self._card_titles: list[str] = []

        self._dialogue_payload: list[dict] | None = None
        self._chat_rows: list[QWidget] = []
        self._chat_entry_widgets: list[QWidget] = []
        self._chat_entry_checkboxes: list[QPushButton] = []
        self._chat_entry_indices: list[int | None] = []
        self._chat_select_mode = False
        self._chat_selected_indices: set[int] = set()
        self._shop_payload = None
        self._shop_action_buttons: dict[tuple[str, str], QPushButton] = {}
        self._shop_owned: dict[str, int] = {}

        self.setObjectName("ControlPanelRoot")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(PANEL_STYLE)
        self.setWindowTitle(APP_NAME)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)

        self._profile_dialog = ProfileDialog(self)

        self._build_ui()
        self.setMinimumSize(1060, 720)
        self.resize(1180, 820)
        self._refresh_skins()
        self._refresh_forms()
        self._refresh_ui_state()

    # ---------------- 卡片与基础控件 ----------------
    def _card(self, title: str):
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(15, 13, 15, 14)
        layout.setSpacing(8)

        title_label = QLabel(title)
        title_label.setObjectName("CardTitle")
        layout.addWidget(title_label)
        self._card_titles.append(title)
        layout.addWidget(self._divider())
        return card, layout

    @staticmethod
    def _divider():
        line = QFrame()
        line.setObjectName("Divider")
        line.setFixedHeight(1)
        return line

    @staticmethod
    def _section_title(text: str):
        label = QLabel(text)
        label.setObjectName("SectionTitle")
        return label

    @staticmethod
    def _muted(text: str, word_wrap: bool = False):
        label = QLabel(text)
        label.setObjectName("Muted")
        label.setWordWrap(word_wrap)
        return label

    @staticmethod
    def _repolish(widget):
        style = widget.style()
        if style is not None:
            style.unpolish(widget)
            style.polish(widget)

    # ---------------- 构建界面 ----------------
    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)

        left = QVBoxLayout()
        left.setSpacing(12)
        self._profile_card = self._build_profile_card()
        self._intimacy_card = self._build_intimacy_card()
        self._health_card = self._build_health_card()
        for card in (self._profile_card, self._intimacy_card, self._health_card):
            card.setFixedWidth(282)
        # 左列不再用底部空白占位：档案卡吸收全部剩余高度（内部上下留白居中），
        # 把亲密度、健康两张卡一起向下推，使健康卡底边与右侧页签面板底边对齐。
        self._profile_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        left.addWidget(self._profile_card, 1)
        left.addWidget(self._intimacy_card, 0)
        left.addWidget(self._health_card, 0)
        root.addLayout(left, 0)

        self._tabs = QTabWidget()
        self._tabs.setObjectName("MainTabs")
        self._tabs.setUsesScrollButtons(False)
        self._chat_tab = self._build_chat_tab()
        self._shop_tab = self._build_shop_tab()
        self._rules_tab = self._build_rules_tab()
        self._appearance_tab = self._build_appearance_tab()
        self._tabs.addTab(self._chat_tab, self.TAB_TITLES[0])
        self._tabs.addTab(self._shop_tab, self.TAB_TITLES[1])
        self._tabs.addTab(self._rules_tab, self.TAB_TITLES[2])
        self._tabs.addTab(self._appearance_tab, self.TAB_TITLES[3])
        root.addWidget(self._tabs, 1)

    def _build_profile_card(self):
        card, layout = self._card("宠物档案")
        # 档案卡会随窗口高度伸展：标题贴顶，下方的「头像—名字—心情—按钮」
        # 作为一个整体在剩余空间里垂直居中，避免多出来的高度全堆在按钮下方。
        layout.addStretch(1)

        # 竖版构图：淡紫圆形光晕 + 原有角色立绘 + 名字在下方。
        # 立绘仍由 PetView 显示原有的形态/情绪 sprite，不替换角色素材。
        self._avatar_frame = QFrame()
        self._avatar_frame.setObjectName("AvatarFrame")
        self._avatar_frame.setFixedWidth(250)
        self._avatar_frame.setMinimumHeight(250)
        avatar_layout = QVBoxLayout(self._avatar_frame)
        avatar_layout.setContentsMargins(12, 12, 12, 12)
        avatar_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._avatar = PetView(size=226)
        avatar_layout.addWidget(self._avatar, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._avatar_frame)

        self._name_label = QLabel(self._pet_name)
        self._name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._name_label.setStyleSheet(
            "QLabel { font-size: 18px; font-weight: 700; color: #302D4D; }"
        )
        layout.addWidget(self._name_label)

        self._emotion_label = QLabel("当前心情：平静")
        self._emotion_label.setObjectName("Muted")
        self._emotion_label.setWordWrap(True)
        self._emotion_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._emotion_label)

        self._profile_button = QPushButton("完整档案")
        self._profile_button.setObjectName("PrimaryButton")
        self._profile_button.setToolTip("查看心情记录、说过的话与行动轨迹")
        self._profile_button.clicked.connect(lambda checked=False: self._open_profile_dialog())
        layout.addWidget(self._profile_button)
        layout.addStretch(1)
        return card

    def _build_intimacy_card(self):
        card, layout = self._card("亲密度")
        row = QHBoxLayout()
        row.addWidget(self._muted("彼此的距离"))
        row.addStretch(1)
        self._intimacy_value_label = QLabel("0 / 100")
        self._intimacy_value_label.setObjectName("ValueLabel")
        row.addWidget(self._intimacy_value_label)
        layout.addLayout(row)
        self._intimacy_bar = QProgressBar()
        self._intimacy_bar.setObjectName("IntimacyBar")
        self._intimacy_bar.setRange(0, 100)
        self._intimacy_bar.setValue(0)
        self._intimacy_bar.setTextVisible(False)
        layout.addWidget(self._intimacy_bar)
        return card

    def _build_health_card(self):
        card, layout = self._card("健康")
        row = QHBoxLayout()
        row.addWidget(self._muted("伙伴的状态"))
        row.addStretch(1)
        self._health_value_label = QLabel("100 / 100")
        self._health_value_label.setObjectName("ValueLabel")
        row.addWidget(self._health_value_label)
        layout.addLayout(row)
        self._health_bar = QProgressBar()
        self._health_bar.setObjectName("HealthBar")
        self._health_bar.setRange(0, 100)
        self._health_bar.setValue(100)
        self._health_bar.setTextVisible(False)
        layout.addWidget(self._health_bar)

        self._revive_button = QPushButton("唤醒伙伴")
        self._revive_button.setObjectName("PrimaryButton")
        self._revive_button.setToolTip("伙伴需要时，用已有的伙伴信物唤它回来")
        self._revive_button.setVisible(False)
        self._revive_button.clicked.connect(
            lambda checked=False: self._send(iface.EVENT_PANEL_REVIVE, {})
        )
        layout.addWidget(self._revive_button, 0, Qt.AlignmentFlag.AlignLeft)
        return card

    # ---------------- 页签一：对话 ----------------
    def _build_chat_tab(self):
        page = QWidget()
        page.setObjectName("TabPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.addWidget(self._section_title("对话"))
        header.addStretch(1)
        self._select_chat_button = QPushButton("选择删除")
        self._select_chat_button.setObjectName("LinkButton")
        self._select_chat_button.setToolTip("勾选一条或多条聊天记录，只删除选中的内容")
        self._select_chat_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._select_chat_button.clicked.connect(
            lambda checked=False: self._set_chat_select_mode(not self._chat_select_mode)
        )
        header.addWidget(self._select_chat_button)
        self._delete_selected_chat_button = QPushButton("删除所选")
        self._delete_selected_chat_button.setObjectName("LinkButton")
        self._delete_selected_chat_button.setStyleSheet(
            "QPushButton#LinkButton { color: #BC6255; font-weight: 700; }"
        )
        self._delete_selected_chat_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._delete_selected_chat_button.setToolTip("删除已勾选的聊天记录")
        self._delete_selected_chat_button.clicked.connect(
            self._on_delete_selected_chat_clicked
        )
        self._delete_selected_chat_button.setVisible(False)
        header.addWidget(self._delete_selected_chat_button)
        self._clear_chat_button = QPushButton("清空聊天记录")
        self._clear_chat_button.setObjectName("LinkButton")
        self._clear_chat_button.setToolTip("删除本机保存的聊天记录（不会影响亲密度、灵石和道具）")
        self._clear_chat_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_chat_button.clicked.connect(self._on_clear_chat_clicked)
        header.addWidget(self._clear_chat_button)
        self._guide_button = QPushButton("玩法引导")
        self._guide_button.setObjectName("LinkButton")
        self._guide_button.setToolTip("看看桌宠能做什么，以及怎么和它互动")
        self._guide_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._guide_button.clicked.connect(
            lambda checked=False: self._safe_call(self._on_guide)
        )
        header.addWidget(self._guide_button)
        self._llm_toggle = QPushButton("本地模型增强：关")
        self._llm_toggle.setObjectName("LinkButton")
        self._llm_toggle.setCheckable(True)
        self._llm_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._llm_toggle.setToolTip(
            "使用本地模型生成回复。\n关闭则使用内置规则对话。"
        )
        self._llm_toggle.toggled.connect(self._on_llm_toggled)
        header.addWidget(self._llm_toggle)
        layout.addLayout(header)

        self._chat_scroll = QScrollArea()
        self._chat_scroll.setWidgetResizable(True)
        self._chat_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._chat_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._chat_scroll.setObjectName("ChatScroll")
        self._chat_scroll.setStyleSheet(
            "QScrollArea#ChatScroll { background-color: #FBFAFF; border: 1px solid #E8E5F5; border-radius: 13px; }"
            "QWidget#ChatContent { background-color: #FBFAFF; border-radius: 13px; }"
        )
        self._chat_content = QWidget()
        self._chat_content.setObjectName("ChatContent")
        self._chat_layout = QVBoxLayout(self._chat_content)
        self._chat_layout.setContentsMargins(12, 12, 12, 12)
        self._chat_layout.setSpacing(8)
        self._chat_layout.addStretch(1)
        self._chat_scroll.setWidget(self._chat_content)
        layout.addWidget(self._chat_scroll, 1)

        input_row = QHBoxLayout()
        input_row.setSpacing(10)
        self._chat_input = ChatInput()
        self._chat_input.submitted.connect(self._submit_local)
        input_row.addWidget(self._chat_input, 1)
        self._local_input = self._chat_input  # 兼容旧属性名
        # 语音输入：按住说话 → 松开识别（离线）。指令用于移动，其余当聊天。
        self._voice_button = QPushButton(self._voice_button_text())
        self._voice_button.setMinimumHeight(40)
        self._voice_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._voice_button.setToolTip(self._voice_button_tooltip())
        self._voice_button.setStyleSheet(
            "QPushButton { background-color: #EFEDFC; border: 1px solid #DCD7F6; border-radius: 9px;"
            " color: #5F57C0; font-weight: 700; padding: 6px 14px; }"
            "QPushButton:hover { background-color: #E5E2FA; }"
            "QPushButton:pressed { background-color: #D8D3F6; }"
            "QPushButton:disabled { color: #B3AECB; border-color: #EDEAF7; }"
        )
        self._voice_button.pressed.connect(self._voice_pressed)
        self._voice_button.released.connect(self._voice_released)
        input_row.addWidget(self._voice_button, 0, Qt.AlignmentFlag.AlignBottom)
        self._local_send_button = QPushButton("发送")
        self._local_send_button.setObjectName("PrimaryButton")
        self._local_send_button.setMinimumHeight(40)
        self._local_send_button.clicked.connect(lambda checked=False: self._submit_local())
        input_row.addWidget(self._local_send_button, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addLayout(input_row)

        hint = self._muted(CHAT_INPUT_HINT)
        self._llm_hint = hint
        layout.addWidget(hint)
        # 语音状态行：在听 / 识别中 / 没听清，都由主程序回报。
        self._voice_status = self._muted("")
        layout.addWidget(self._voice_status)
        # 语音回复：本机离线克隆音色念气泡文字。面板复选框契约为 2 个，这里用可勾选按钮。
        voice_reply_row = QHBoxLayout()
        voice_reply_row.setSpacing(8)
        self._voice_reply_button = QPushButton("🗣 语音回复：关")
        self._voice_reply_button.setCheckable(True)
        self._voice_reply_button.setMinimumHeight(34)
        self._voice_reply_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._voice_reply_button.setToolTip(
            "开启后会念出气泡文字。"
        )
        self._voice_reply_button.setStyleSheet(
            "QPushButton { background-color: #F6F5FC; border: 1px solid #E2DEF4; border-radius: 9px;"
            " color: #6C64C8; font-weight: 700; padding: 5px 12px; }"
            "QPushButton:hover { background-color: #EFEDFC; }"
            "QPushButton:checked { background-color: #DCD7F6; border-color: #C9C2EE; color: #4A43A8; }"
            "QPushButton:disabled { color: #B3AECB; border-color: #EDEAF7; }"
        )
        self._voice_reply_button.toggled.connect(self._voice_reply_toggled)
        voice_reply_row.addWidget(self._voice_reply_button, 0)
        self._voice_combo = QComboBox()
        self._voice_combo.setMinimumWidth(140)
        self._voice_combo.setToolTip("语音回复使用的离线参考音色。")
        self._voice_combo.currentTextChanged.connect(self._voice_profile_changed)
        self._voice_combo.setEnabled(False)
        voice_reply_row.addWidget(self._voice_combo, 1)
        layout.addLayout(voice_reply_row)
        return page

    # ---------------- 语音回复（开关 + 音色） ----------------
    def _voice_reply_toggled(self, checked):
        on = bool(checked)
        self._voice_reply_on = on
        button = getattr(self, "_voice_reply_button", None)
        if button is not None:
            button.setText("🗣 语音回复：开" if on else "🗣 语音回复：关")
        if self._syncing_voice:
            return
        callback = getattr(self, "_on_voice_reply", None)
        if callable(callback):
            try:
                callback(on)
            except Exception:
                pass

    def _voice_profile_changed(self, name):
        if self._syncing_voice:
            return
        callback = getattr(self, "_on_voice_profile", None)
        if callable(callback) and name:
            try:
                callback(str(name))
            except Exception:
                pass

    def set_voice_reply(self, on: bool):
        """外部（启动读配置）回填开关，不触发回调。"""
        self._syncing_voice = True
        try:
            self._voice_reply_on = bool(on)
            button = getattr(self, "_voice_reply_button", None)
            if button is not None:
                button.setChecked(bool(on))
                button.setText("🗣 语音回复：开" if on else "🗣 语音回复：关")
        finally:
            self._syncing_voice = False

    def set_voice_profiles(self, names, current: str = ""):
        """回填音色下拉；列表为空时禁用（没有可用音色）。"""
        combo = getattr(self, "_voice_combo", None)
        if combo is None:
            return
        self._syncing_voice = True
        try:
            combo.clear()
            items = [str(n) for n in (names or []) if str(n)]
            if items:
                combo.addItems(items)
                if current and current in items:
                    combo.setCurrentText(current)
            combo.setEnabled(bool(items))
        finally:
            self._syncing_voice = False

    def set_voice_reply_available(self, available: bool, reason: str = ""):
        """没有合成模型时把开关变灰并说明原因，避免用户以为坏了。"""
        button = getattr(self, "_voice_reply_button", None)
        combo = getattr(self, "_voice_combo", None)
        if button is not None:
            button.setEnabled(bool(available))
            if not available:
                button.setToolTip(reason or "没有找到语音合成模型（models/tts），只能用文字气泡。")
        if combo is not None and not available:
            combo.setEnabled(False)

    # ---------------- 语音输入按钮 ----------------
    def _voice_button_text(self):
        if not getattr(self, "_voice_available_state", True):
            return "🎙 语音不可用"
        hotkey = str(getattr(self, "_voice_hotkey", "") or "").strip()
        return f"🎙 按住说话（{hotkey}）" if hotkey else "🎙 按住说话"

    def _voice_button_tooltip(self):
        if not getattr(self, "_voice_available_state", True):
            return "没有检测到麦克风或语音模型，文字输入照常可用。"
        hotkey = str(getattr(self, "_voice_hotkey", "") or "").strip()
        trigger = f"按住按钮或快捷键 {hotkey} 说话" if hotkey else "按住说话"
        return (
            trigger + "，松开自动识别；可指令“去右上角/往左一点/放大一点/缩小一点/"
            "恢复大小/过来/别动”，其余当作聊天。"
        )

    def set_voice_hotkey(self, key):
        """把 settings 里的说话热键显示在按钮上；无效值回退 F8。"""
        hotkey = str(key or "").strip().upper()
        if not (
            hotkey.startswith("F")
            and hotkey[1:].isdigit()
            and hotkey[1:] == str(int(hotkey[1:]))
            and 1 <= int(hotkey[1:]) <= 12
        ):
            hotkey = "F8"
        self._voice_hotkey = hotkey
        button = getattr(self, "_voice_button", None)
        if button is not None and button.text() != "🔴 松开结束":
            button.setText(self._voice_button_text())
            button.setToolTip(self._voice_button_tooltip())

    def _voice_pressed(self):
        """按下即开始录音；没有宿主回调时保持静默（单元测试场景）。"""
        button = getattr(self, "_voice_button", None)
        if button is not None:
            button.setText("🔴 松开结束")
        callback = getattr(self, "_on_voice_start", None)
        if callable(callback):
            try:
                callback()
            except Exception:
                pass

    def _voice_released(self):
        button = getattr(self, "_voice_button", None)
        if button is not None:
            button.setText(self._voice_button_text())
        callback = getattr(self, "_on_voice_stop", None)
        if callable(callback):
            try:
                callback()
            except Exception:
                pass

    def set_voice_status(self, text):
        """更新语音提示行（“在听…”“识别中…”“没听清”等）。"""
        label = getattr(self, "_voice_status", None)
        if label is not None:
            label.setText(str(text or ""))

    def set_voice_available(self, available: bool):
        """没有麦克风 / 没有模型时禁用按钮并说明原因，不影响文字输入。"""
        button = getattr(self, "_voice_button", None)
        self._voice_available_state = bool(available)
        if button is not None:
            button.setEnabled(bool(available))
            button.setText(self._voice_button_text())
            button.setToolTip(self._voice_button_tooltip())

    def append_user_text(self, text):
        """把语音识别出的用户话语直接补进对话流（与手动输入一致）。"""
        if not isinstance(text, str) or not text.strip():
            return
        try:
            self._append_chat_bubble("user", text.strip())
        except Exception:
            pass

    def _on_llm_toggled(self, checked):
        """勾选/取消“本地模型增强”。回调为空时忽略（例如单元测试里没有宿主）。"""
        toggle = getattr(self, "_llm_toggle", None)
        if toggle is not None:
            toggle.setText("本地模型增强：" + ("开" if checked else "关"))
        callback = getattr(self, "_on_llm_toggle", None)
        if not callable(callback):
            return
        try:
            callback(bool(checked))
        except Exception:
            pass

    def sync_llm_status(self):
        """宿主在预热/降级状态变化时刷新底部提示。"""
        self._sync_llm_state()

    def _sync_llm_state(self):
        """把宿主报告的“可用/已启用”同步到复选框，避免界面与实际不一致。"""
        toggle = getattr(self, "_llm_toggle", None)
        getter = getattr(self, "_get_llm_state", None)
        if toggle is None or not callable(getter):
            return
        try:
            state = getter()
        except Exception:
            return
        if not isinstance(state, (list, tuple)) or len(state) < 2:
            return
        available, enabled = bool(state[0]), bool(state[1])
        status = (
            state[2].strip()
            if len(state) >= 3 and isinstance(state[2], str)
            else ""
        )
        blocked = toggle.blockSignals(True)
        try:
            toggle.setEnabled(available)
            toggle.setChecked(enabled)
            toggle.setText("本地模型增强：" + ("开" if (available and enabled) else "关"))
        finally:
            toggle.blockSignals(blocked)
        if not available:
            toggle.setToolTip(status or "本地模型暂不可用，当前使用内置规则对话。")
        hint = getattr(self, "_llm_hint", None)
        if hint is not None:
            hint.setText(status or CHAT_INPUT_HINT)

    def _chat_bubble_row(self, role: str, text: str):
        row_widget = QWidget()
        row_widget.setObjectName("ChatRow")
        row_widget.setStyleSheet("QWidget#ChatRow { background-color: transparent; }")
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        bubble = QLabel(text)
        bubble.setObjectName("UserBubble" if role == "user" else "PetBubble")
        bubble.setTextFormat(Qt.TextFormat.PlainText)
        bubble.setWordWrap(True)
        bubble.setMaximumWidth(500)
        bubble.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if role == "user":
            bubble.setStyleSheet(
                "QLabel#UserBubble { background-color: #BBDDFD; color: #20365E;"
                " border: 1px solid #A9CEF5; border-radius: 13px; padding: 8px 11px; font-size: 13px; }"
            )
            row.addStretch(1)
            row.addWidget(bubble, 0, Qt.AlignmentFlag.AlignRight)
        else:
            bubble.setStyleSheet(
                "QLabel#PetBubble { background-color: #F8F7FE; color: #302D4D;"
                " border: 1px solid #ECEAF8; border-radius: 13px; padding: 8px 11px; font-size: 13px; }"
            )
            row.addWidget(bubble, 0, Qt.AlignmentFlag.AlignLeft)
            row.addStretch(1)
        # QLabel 开启 wordWrap 后 sizeHint 会过于保守；按文本最长行给出最小宽度，
        # 短句不挤成竖条，长句到 500px 后再自然换行。
        bubble.ensurePolished()
        metrics = bubble.fontMetrics()
        lines = text.splitlines() or [text]
        widest = max((metrics.horizontalAdvance(line) for line in lines), default=0)
        bubble.setMinimumWidth(min(500, max(112, widest + 34)))
        return row_widget

    def _create_chat_entry(self, row, role: str, raw_index: int | None):
        """把气泡行包一层：管理模式下在靠气泡的一侧显示自绘勾选按钮。"""
        entry = QWidget()
        entry.setObjectName("ChatEntry")
        entry.setStyleSheet("QWidget#ChatEntry { background-color: transparent; }")
        layout = QHBoxLayout(entry)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        pick = QPushButton("")
        pick.setObjectName("ChatPickButton")
        pick.setCheckable(True)
        pick.setFixedSize(24, 24)
        pick.setCursor(Qt.CursorShape.PointingHandCursor)
        pick.setToolTip("勾选这条聊天记录以便删除")
        pick.setStyleSheet(
            "QPushButton#ChatPickButton { background-color: #FFFFFF; color: #FFFFFF;"
            " border: 1px solid #C8C0E5; border-radius: 7px; padding: 0;"
            " font-size: 14px; font-weight: 700; }"
            "QPushButton#ChatPickButton:hover { border-color: #8E84D8; background-color: #F5F2FF; }"
            "QPushButton#ChatPickButton:checked { background-color: #7A72D8; border-color: #7A72D8; }"
        )
        checked = raw_index is not None and raw_index in self._chat_selected_indices
        pick.setChecked(checked)
        pick.setText("✓" if checked else "")
        pick.setVisible(self._chat_select_mode)
        pick.toggled.connect(
            lambda flag, idx=raw_index, button=pick: self._on_chat_checkbox_toggled(idx, flag, button)
        )
        if role == "user":
            layout.addWidget(row, 1)
            layout.addWidget(pick, 0, Qt.AlignmentFlag.AlignVCenter)
        else:
            layout.addWidget(pick, 0, Qt.AlignmentFlag.AlignVCenter)
            layout.addWidget(row, 1)
        self._chat_entry_widgets.append(entry)
        self._chat_entry_checkboxes.append(pick)
        self._chat_entry_indices.append(raw_index)
        return entry

    def _append_chat_bubble(self, role: str, text: str):
        if role not in ("user", "pet") or not isinstance(text, str) or not text.strip():
            return
        row = self._chat_bubble_row(role, text.strip())
        self._chat_rows.append(row)
        entry = self._create_chat_entry(row, role, None)
        self._chat_layout.insertWidget(max(0, self._chat_layout.count() - 1), entry)
        self._update_chat_action_buttons()
        self._scroll_chat_to_bottom()

    def _clear_chat_layout(self):
        while self._chat_layout.count():
            item = self._chat_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._chat_rows = []
        self._chat_entry_widgets = []
        self._chat_entry_checkboxes = []
        self._chat_entry_indices = []

    def _rebuild_chat(self, messages, raw_indices=None):
        self._clear_chat_layout()
        if raw_indices is None:
            raw_indices = list(range(len(messages)))
        for position, entry in enumerate(messages):
            if not isinstance(entry, dict):
                continue
            role = entry.get("role")
            text = entry.get("text")
            if role in ("user", "pet") and isinstance(text, str) and text.strip():
                row = self._chat_bubble_row(role, text.strip())
                self._chat_rows.append(row)
                raw_index = raw_indices[position] if position < len(raw_indices) else None
                wrapper = self._create_chat_entry(row, role, raw_index)
                self._chat_layout.addWidget(wrapper)
        self._chat_layout.addStretch(1)
        self._scroll_chat_to_bottom()

    def _update_chat_action_buttons(self):
        has_rows = bool(self._chat_rows)
        select = getattr(self, "_select_chat_button", None)
        if select is not None:
            select.setText("取消选择" if self._chat_select_mode else "选择删除")
            select.setEnabled(has_rows or self._chat_select_mode)
        clear = getattr(self, "_clear_chat_button", None)
        if clear is not None:
            # 管理记录期间先收起一键清空，避免两种删除操作混淆；退出选择即可恢复。
            clear.setEnabled(has_rows and not self._chat_select_mode)
        delete = getattr(self, "_delete_selected_chat_button", None)
        if delete is not None:
            count = len(self._chat_selected_indices)
            delete.setVisible(self._chat_select_mode)
            delete.setEnabled(self._chat_select_mode and count > 0)
            delete.setText(f"删除所选（{count}）" if count else "删除所选")

    def _set_chat_select_mode(self, enabled: bool):
        enabled = bool(enabled) and bool(self._chat_rows)
        self._chat_select_mode = enabled
        self._chat_selected_indices.clear()
        for pick in list(self._chat_entry_checkboxes):
            pick.blockSignals(True)
            pick.setChecked(False)
            pick.setText("")
            pick.setVisible(enabled)
            pick.blockSignals(False)
        self._update_chat_action_buttons()

    def _on_chat_checkbox_toggled(self, raw_index, checked, button=None):
        if raw_index is None or not self._chat_select_mode:
            return
        if checked:
            self._chat_selected_indices.add(raw_index)
        else:
            self._chat_selected_indices.discard(raw_index)
        if button is not None:
            button.setText("✓" if checked else "")
        self._update_chat_action_buttons()

    def _on_delete_selected_chat_clicked(self):
        if not self._chat_select_mode:
            return
        indices = sorted(self._chat_selected_indices)
        count = len(indices)
        if count <= 0:
            return
        if not ConfirmDialog.ask(
            self,
            title="删除所选聊天记录？",
            message=f"将删除选中的 {count} 条聊天记录，以及对应的「完整档案 → 说过的话」。",
            detail="其余聊天记录不受影响；亲密度、规则、灵石、道具与外观也不会改变。此操作不能恢复。",
            confirm_text=f"删除 {count} 条",
            cancel_text="取消",
            danger=True,
        ):
            return
        sent = self._send(
            iface.EVENT_PANEL_DELETE_CHAT_MESSAGES, {iface.PARAM_INDICES: indices}
        )
        if sent:
            self._set_chat_select_mode(False)
            self._refresh_ui_state()

    def _scroll_chat_to_bottom(self):
        scrollbar = self._chat_scroll.verticalScrollBar()

        def _scroll():
            try:
                scrollbar.setValue(scrollbar.maximum())
            except RuntimeError:
                pass

        _scroll()
        QTimer.singleShot(0, _scroll)

    def _update_dialogue(self, state):
        dialogue = state.get("dialogue") if isinstance(state.get("dialogue"), dict) else {}
        raw_messages = dialogue.get("messages") if isinstance(dialogue.get("messages"), list) else []
        messages: list[dict] = []
        raw_indices: list[int] = []
        for raw_index, entry in enumerate(raw_messages):
            if not isinstance(entry, dict):
                continue
            role = entry.get("role")
            text = entry.get("text")
            if role in ("user", "pet") and isinstance(text, str) and text.strip():
                messages.append({"role": role, "text": text})
                raw_indices.append(raw_index)
        if messages == self._dialogue_payload:
            self._update_chat_action_buttons()
            return
        # 新消息到来/外部刷新会改变下标与行数，先安全退出选择，避免错删。
        if self._chat_select_mode:
            self._set_chat_select_mode(False)
        self._dialogue_payload = copy.deepcopy(messages)
        self._rebuild_chat(messages, raw_indices)
        self._update_chat_action_buttons()

    def _on_clear_chat_clicked(self):
        if not self._chat_rows:
            return
        if ConfirmDialog.ask(
            self,
            title="清空聊天记录？",
            message="将删除本机保存的聊天记录和「完整档案 → 说过的话」。",
            detail="亲密度、规则、灵石、道具与外观不受影响。此操作不能恢复。",
            confirm_text="清空记录",
            cancel_text="取消",
            danger=True,
        ):
            self._clear_chat()

    def _clear_chat(self):
        """向宿主发送清空事件并立即刷新聊天区（测试可直接调用，无需弹窗）。"""
        sent = self._send(iface.EVENT_PANEL_CLEAR_CHAT, {})
        if sent:
            self._set_chat_select_mode(False)
            self._refresh_ui_state()
        return sent

    def _submit_local(self):
        text = self._chat_input.toPlainText().strip()
        if not text:
            return
        if self._chat_select_mode:
            self._set_chat_select_mode(False)
        self._chat_input.clear()
        # 先乐观显示用户消息；真实核心会同步落盘并返回伙伴回复，随后整表刷新。
        self._append_chat_bubble("user", text)
        self._send(iface.EVENT_PANEL_TALK, {iface.PARAM_TEXT: text})
        self._refresh_ui_state()

    # ---------------- 页签二：道具商店 ----------------
    def _build_shop_tab(self):
        page = QWidget()
        page.setObjectName("TabPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_col.addWidget(self._section_title("道具商店"))
        header.addLayout(title_col, 1)
        self._stone_balance_label = QLabel("◆ 灵石 0")
        self._stone_balance_label.setObjectName("StoneBalance")
        header.addWidget(self._stone_balance_label, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header)

        self._shop_notice_label = QLabel("")
        self._shop_notice_label.setObjectName("ShopNotice")
        self._shop_notice_label.setProperty("notice_kind", "hint")
        self._shop_notice_label.setWordWrap(True)
        self._shop_notice_label.setVisible(False)
        layout.addWidget(self._shop_notice_label)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._shop_content = QWidget()
        self._shop_layout = QVBoxLayout(self._shop_content)
        self._shop_layout.setContentsMargins(2, 2, 6, 2)
        self._shop_layout.setSpacing(8)
        self._shop_layout.addStretch(1)
        scroll.setWidget(self._shop_content)
        layout.addWidget(scroll, 1)
        return page

    def _clear_layout_widgets(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
            child_layout = item.layout()
            if child_layout is not None:
                self._clear_layout_widgets(child_layout)

    def _shop_button(self, text, action, item_id, handler, object_name=""):
        button = QPushButton(text)
        if object_name:
            button.setObjectName(object_name)
        button.setProperty("item_id", item_id)
        button.setProperty("shop_action", action)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda checked=False, iid=item_id: handler(iid))
        return button

    def _rebuild_shop(self, catalog, owned, categories, equipped=None):
        self._clear_layout_widgets(self._shop_layout)
        self._shop_action_buttons = {}
        equipped = equipped if isinstance(equipped, dict) else {}
        for category_id, category_label in categories:
            items = [
                item for item in catalog
                if isinstance(item, dict) and item.get("category") == category_id
            ]
            if not items:
                continue
            shelf_label = QLabel(category_label)
            shelf_label.setObjectName("ShelfTitle")
            self._shop_layout.addWidget(shelf_label)
            for item in items:
                card = self._build_shop_item_card(item, owned, equipped)
                self._shop_layout.addWidget(card)
        self._shop_layout.addStretch(1)

    def _build_shop_item_card(self, item: dict, owned: dict, equipped: dict | None = None):
        item_id = str(item.get("id", ""))
        name = str(item.get("name", "道具"))
        species = str(item.get("species", "any"))
        price = item.get("price")
        effect = item.get("effect") if isinstance(item.get("effect"), dict) else {}
        effect_type = str(effect.get("type", ""))
        slot = str(effect.get("slot", ""))
        value = str(effect.get("value", ""))
        equipped = equipped if isinstance(equipped, dict) else {}
        removable = effect_type == "equip" and slot in ("headwear", "accessory")
        is_equipped = removable and str(equipped.get(slot) or "") == value
        count = int(owned.get(item_id, item.get("owned", 0)) or 0)
        permanent = bool(item.get("permanent"))

        card = QFrame()
        card.setObjectName("ShopItem")
        card.setProperty("item_id", item_id)
        row = QHBoxLayout(card)
        row.setContentsMargins(14, 10, 14, 11)
        row.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(4)
        name_row = QHBoxLayout()
        name_row.setSpacing(6)
        name_label = QLabel(name)
        name_label.setObjectName("ShopItemName")
        name_row.addWidget(name_label)
        if removable:
            # 头饰/配饰只在 Q版立绘上绘制；在商品卡上明确标出适用范围。
            tag_text = "Q版专用"
        elif species == "any":
            tag_text = "通用"
        elif species == "cat":
            tag_text = "仅猫形态"
        else:
            tag_text = str(species) + "专属"
        tag_label = QLabel(tag_text)
        tag_label.setObjectName("ShopTag")
        name_row.addWidget(tag_label)
        name_row.addStretch(1)
        left.addLayout(name_row)
        desc_label = QLabel(str(item.get("description", "")))
        desc_label.setObjectName("Muted")
        desc_label.setWordWrap(True)
        left.addWidget(desc_label)
        owned_label = QLabel("已拥有" if permanent and count > 0 else "持有 × %d" % count)
        owned_label.setObjectName("Muted")
        left.addWidget(owned_label)
        row.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(6)
        price_label = QLabel("免费入口" if price is None else "◆ %d 灵石" % int(price))
        price_label.setObjectName("ShopPrice")
        price_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        right.addWidget(price_label)
        buttons_row = QHBoxLayout()
        buttons_row.setSpacing(6)
        buttons_row.addStretch(1)

        if effect_type == "claim_free_coin":
            claim_button = self._shop_button(
                "不会补货", "claim", item_id, self._on_shop_claim, "LinkButton"
            )
            buttons_row.addWidget(claim_button)
            self._shop_action_buttons[(item_id, "claim")] = claim_button
        else:
            buy_button = self._shop_button("购买", "buy", item_id, self._on_shop_buy)
            buttons_row.addWidget(buy_button)
            self._shop_action_buttons[(item_id, "buy")] = buy_button
            if is_equipped:
                use_button = self._shop_button(
                    "卸下", "unequip", item_id, self._on_shop_unequip, "LinkButton",
                )
                use_action = "unequip"
            else:
                use_button = self._shop_button(
                    "装备" if effect_type == "equip" else "使用",
                    "use", item_id, self._on_shop_use, "LinkButton",
                )
                use_action = "use"
            use_button.setVisible(count > 0 or is_equipped)
            buttons_row.addWidget(use_button)
            self._shop_action_buttons[(item_id, use_action)] = use_button
        right.addLayout(buttons_row)
        row.addLayout(right, 0)
        return card

    def _on_shop_buy(self, item_id):
        self._send(iface.EVENT_PANEL_SHOP_BUY, {iface.PARAM_ITEM_ID: item_id})
        self._refresh_ui_state()

    def _on_shop_use(self, item_id):
        self._send(iface.EVENT_PANEL_SHOP_USE, {iface.PARAM_ITEM_ID: item_id})
        self._refresh_ui_state()

    def _on_shop_unequip(self, item_id):
        self._send(iface.EVENT_PANEL_SHOP_UNEQUIP, {iface.PARAM_ITEM_ID: item_id})
        self._refresh_ui_state()

    def _on_shop_claim(self, item_id=None):
        self._send(iface.EVENT_PANEL_CLAIM_FREE_COIN, {})
        self._refresh_ui_state()

    def _update_shop(self, state):
        shop_state = state.get("shop") if isinstance(state.get("shop"), dict) else {}
        inventory = state.get("inventory") if isinstance(state.get("inventory"), dict) else {}
        balance = shop_state.get("balance", 0)
        try:
            balance = max(0, int(balance))
        except (TypeError, ValueError, OverflowError):
            balance = 0
        self._stone_balance_label.setText("◆ 灵石 %d" % balance)
        owned_raw = shop_state.get("owned") if isinstance(shop_state.get("owned"), dict) else {}
        owned = inventory.get("owned") if isinstance(inventory.get("owned"), dict) else owned_raw
        equipped_raw = inventory.get("equipped") if isinstance(inventory.get("equipped"), dict) else {}
        if not equipped_raw and isinstance(shop_state.get("equipped"), dict):
            equipped_raw = shop_state["equipped"]
        equipped = {
            str(slot): str(value)
            for slot, value in equipped_raw.items()
            if isinstance(slot, str) and isinstance(value, str)
        }
        catalog = shop_state.get("catalog") if isinstance(shop_state.get("catalog"), list) else []
        # 信息披露的第二道保险：即使外部误传了整张商品表，未触发对应状态前也不渲染隐藏入口。
        life_state = state.get("life") if isinstance(state.get("life"), dict) else {}
        life_status = str(life_state.get("status") or iface.STATUS_HEALTHY)
        catalog = [
            item for item in catalog
            if isinstance(item, dict)
            and (not item.get("requires_status") or item.get("requires_status") == life_status)
        ]
        categories_raw = shop_state.get("categories") if isinstance(shop_state.get("categories"), list) else []
        categories: list[tuple[str, str]] = []
        for category in categories_raw:
            if isinstance(category, dict) and isinstance(category.get("id"), str):
                categories.append((category["id"], str(category.get("label") or category["id"])))
        if not categories:
            categories = list(SHOP_CATEGORY_FALLBACK)

        signature_items = tuple(
            (
                str(item.get("id")), str(item.get("name")), item.get("price"),
                int(owned.get(str(item.get("id")), item.get("owned", 0)) or 0),
                str(item.get("description", "")), item.get("permanent"),
                str(item.get("species", "any")),
                str((item.get("effect") or {}).get("type", "")),
            )
            for item in catalog if isinstance(item, dict)
        )
        payload = (balance, signature_items, tuple(categories), tuple(sorted(equipped.items())))
        if payload != self._shop_payload:
            self._shop_payload = payload
            self._shop_owned = {str(k): int(v) for k, v in owned.items()}
            self._rebuild_shop(
                [item for item in catalog if isinstance(item, dict)], owned, categories, equipped
            )

        notice = shop_state.get("notice")
        kind = shop_state.get("notice_kind")
        if not isinstance(notice, str) or not notice.strip():
            notice = ""
        if kind not in ("success", "error"):
            kind = "hint"
        if notice:
            self._shop_notice_label.setText(notice)
            self._shop_notice_label.setProperty("notice_kind", kind)
            self._shop_notice_label.setVisible(True)
            self._repolish(self._shop_notice_label)
        else:
            self._shop_notice_label.setVisible(False)

    # ---------------- 页签三：饲养规则 ----------------
    def _build_rules_tab(self):
        page = QWidget()
        page.setObjectName("TabPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(9)

        header = QHBoxLayout()
        header.addWidget(self._section_title("饲养规则图鉴"))
        header.addStretch(1)
        self._rules_count_label = QLabel("已解锁 0 / 14")
        self._rules_count_label.setObjectName("RuleCountChip")
        header.addWidget(self._rules_count_label)
        layout.addLayout(header)

        self._rule_toast = QLabel("新规则已解锁，已收入图鉴")
        self._rule_toast.setObjectName("RuleToast")
        self._rule_toast.setVisible(False)
        layout.addWidget(self._rule_toast)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        self._rules_layout = QVBoxLayout(content)
        self._rules_layout.setContentsMargins(2, 2, 6, 2)
        self._rules_layout.setSpacing(4)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)
        return page

    def _update_rules(self, state):
        raw_rules = state.get("rules") if isinstance(state.get("rules"), list) else []
        rules: list[dict] = []
        for rule in raw_rules:
            if not isinstance(rule, dict):
                continue
            rule_id = rule.get("id")
            if not isinstance(rule_id, str) or not rule_id:
                continue
            rules.append({
                "id": rule_id,
                "text": rule.get("text") if isinstance(rule.get("text"), str) else "",
                "unlocked": bool(rule.get("unlocked")),
            })

        ids = tuple(rule["id"] for rule in rules)
        if ids != self._rule_ids:
            self._rebuild_rule_rows(rules)
            self._rule_ids = ids

        self._rules_by_id = {rule["id"]: rule for rule in rules}
        unlocked = {rule["id"] for rule in rules if rule["unlocked"]}
        new_ids = set()
        if self._known_unlocked is not None:
            new_ids = unlocked - self._known_unlocked
        self._known_unlocked = set(unlocked)

        total = len(rules) if rules else 14
        unlocked_count = len(unlocked)
        self._rules_count_label.setText("已解锁 %d / %d" % (unlocked_count, total))
        self._tabs.setTabText(TAB_RULES, "饲养规则（已解锁 %d/%d）" % (unlocked_count, total))

        payload = tuple(
            (rule["id"], rule["unlocked"], rule["text"] if rule["unlocked"] else "")
            for rule in rules
        )
        if payload == self._rules_payload and not new_ids:
            return
        self._rules_payload = payload
        if new_ids:
            self._highlight_rule_ids |= new_ids
            self._rule_toast.setVisible(True)
            self._rule_highlight_timer.start(2200)
        self._apply_rule_styles()

    def _rebuild_rule_rows(self, rules):
        while self._rules_layout.count():
            item = self._rules_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._rule_labels = {}
        for rule in rules:
            label = QLabel()
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setProperty("rule_state", "locked")
            self._rules_layout.addWidget(label)
            self._rule_labels[rule["id"]] = label
        self._rules_layout.addStretch(1)

    def _apply_rule_styles(self):
        for rule_id, label in self._rule_labels.items():
            rule = self._rules_by_id.get(rule_id, {})
            unlocked = bool(rule.get("unlocked"))
            if unlocked:
                text = rule.get("text") or ""
                label.setText("• " + text)
            else:
                label.setText("？？？")
            if rule_id in self._highlight_rule_ids:
                state_name = "new"
            elif unlocked:
                state_name = "unlocked"
            else:
                state_name = "locked"
            label.setProperty("rule_state", state_name)
            label.setStyleSheet(RULE_STYLES[state_name])

    def _clear_rule_highlights(self):
        self._highlight_rule_ids.clear()
        self._rule_toast.setVisible(False)
        self._apply_rule_styles()

    # ---------------- 页签四：外观显示 ----------------
    def _build_appearance_tab(self):
        page = QWidget()
        page.setObjectName("TabPage")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(4, 2, 6, 8)
        layout.setSpacing(10)

        # 皮肤与装扮
        look_card, look_layout = self._sub_card("皮肤与装扮")
        form_row = QHBoxLayout()
        form_row.addWidget(QLabel("形态"))
        self._form_combo = QComboBox()
        self._form_combo.setMinimumWidth(150)
        self._form_combo.currentIndexChanged.connect(self._on_form_changed)
        form_row.addWidget(self._form_combo, 1)
        look_layout.addLayout(form_row)

        skin_row = QHBoxLayout()
        skin_row.addWidget(QLabel("皮肤"))
        self._skin_combo = QComboBox()
        self._skin_combo.setMinimumWidth(150)
        self._skin_combo.currentIndexChanged.connect(self._on_skin_changed)
        skin_row.addWidget(self._skin_combo, 1)
        look_layout.addLayout(skin_row)
        self._equipped_label = QLabel("头饰：无 · 配饰：无")
        self._equipped_label.setObjectName("Muted")
        self._equipped_label.setWordWrap(True)
        look_layout.addWidget(self._equipped_label)
        layout.addWidget(look_card)

        # 窗口与缩放
        display_card, display_layout = self._sub_card("显示与缩放")
        display_row = QHBoxLayout()
        self._visibility_button = QPushButton("显示/隐藏")
        self._visibility_button.clicked.connect(
            lambda checked=False: self._safe_call(self._on_toggle_visible)
        )
        display_row.addWidget(self._visibility_button)
        self._position_button = QPushButton("回到默认位置")
        self._position_button.clicked.connect(
            lambda checked=False: self._safe_call(self._on_reset_position)
        )
        display_row.addWidget(self._position_button)
        display_row.addStretch(1)
        display_layout.addLayout(display_row)

        zoom_row = QHBoxLayout()
        zoom_row.addWidget(QLabel("缩放"))
        self._zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self._zoom_slider.setRange(ZOOM_MIN, ZOOM_MAX)
        self._zoom_slider.setValue(ZOOM_DEFAULT)
        self._zoom_slider.setSingleStep(10)
        self._zoom_slider.setPageStep(50)
        self._zoom_slider.valueChanged.connect(self._on_zoom_slider_changed)
        zoom_row.addWidget(self._zoom_slider, 1)
        self._zoom_value_label = QLabel("100%")
        self._zoom_value_label.setMinimumWidth(44)
        self._zoom_value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        zoom_row.addWidget(self._zoom_value_label)
        display_layout.addLayout(zoom_row)

        zoom_buttons = QHBoxLayout()
        zoom_in = QPushButton("放大")
        zoom_in.clicked.connect(lambda checked=False: self._safe_call(self._on_zoom_in))
        zoom_out = QPushButton("缩小")
        zoom_out.clicked.connect(lambda checked=False: self._safe_call(self._on_zoom_out))
        zoom_reset = QPushButton("重置大小")
        zoom_reset.clicked.connect(lambda checked=False: self._safe_call(self._on_zoom_reset))
        zoom_buttons.addWidget(zoom_in)
        zoom_buttons.addWidget(zoom_out)
        zoom_buttons.addWidget(zoom_reset)
        zoom_buttons.addStretch(1)
        display_layout.addLayout(zoom_buttons)
        layout.addWidget(display_card)

        # 互动偏好
        pref_card, pref_layout = self._sub_card("互动偏好")
        intensity_row = QHBoxLayout()
        intensity_row.addWidget(QLabel("互动强度"))
        self._intensity_combo = QComboBox()
        for label, level in INTENSITY_ITEMS:
            self._intensity_combo.addItem(label, level)
        self._intensity_combo.setToolTip("控制动画频率与触发灵敏度")
        self._intensity_combo.currentIndexChanged.connect(self._on_intensity_changed)
        intensity_row.addWidget(self._intensity_combo)
        intensity_row.addStretch(1)
        pref_layout.addLayout(intensity_row)

        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("行为模式"))
        self._mode_combo = QComboBox()
        for mode in autonomy_mod.BEHAVIOR_MODES:
            self._mode_combo.addItem(autonomy_mod.MODE_LABELS.get(mode, mode), mode)
        self._mode_combo.setToolTip("自动：自己安排；待机：原地待着；巡逻：在桌面来回走")
        self._mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        mode_row.addWidget(self._mode_combo)
        mode_row.addStretch(1)
        pref_layout.addLayout(mode_row)
        layout.addWidget(pref_card)

        # 键鼠同步联动
        key_card, key_layout = self._sub_card("键鼠同步联动")
        self._keymouse_enabled_check = QCheckBox("开启键鼠同步")
        self._keymouse_enabled_check.toggled.connect(self._on_keymouse_enabled_toggled)
        key_layout.addWidget(self._keymouse_enabled_check)
        self._keymouse_privacy_check = QCheckBox("隐私模式（隐藏具体键名，只做动作）")
        self._keymouse_privacy_check.toggled.connect(self._on_keymouse_privacy_toggled)
        key_layout.addWidget(self._keymouse_privacy_check)
        self._keyboard_toggle_button = QPushButton("显示键盘")
        self._keyboard_toggle_button.setObjectName("LinkButton")
        self._keyboard_toggle_button.setCheckable(True)
        self._keyboard_toggle_button.setToolTip("显示/隐藏跟随真实按键的字块反馈")
        self._keyboard_toggle_button.toggled.connect(self._on_keyboard_visibility_toggled)
        key_layout.addWidget(self._keyboard_toggle_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(key_card)

        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        return page

    def _sub_card(self, title: str):
        card = QFrame()
        card.setObjectName("SubCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 13)
        layout.setSpacing(8)
        title_label = QLabel(title)
        title_label.setObjectName("SectionLabel")
        layout.addWidget(title_label)
        return card, layout

    # ---------------- 完整档案弹窗 ----------------
    def _open_profile_dialog(self):
        if not self._profile_dialog.isVisible():
            self._profile_dialog.reset_fold()
        self._profile_dialog.set_data(self._ui_state.get("records", {}))
        self._profile_dialog.show()
        self._profile_dialog.raise_()
        self._profile_dialog.activateWindow()

    def _close_profile_dialog(self):
        self._profile_dialog.close()

    # 兼容旧访问：记录列表已经迁入弹窗，属性仍可只读访问。
    @property
    def _mood_list(self):
        return self._profile_dialog._mood_list

    @property
    def _speech_list(self):
        return self._profile_dialog._speech_list

    @property
    def _trajectory_list(self):
        return self._profile_dialog._trajectory_list

    @property
    def _trajectory_toggle(self):
        return self._profile_dialog._trajectory_toggle

    @property
    def _trajectory_expanded(self):
        return self._profile_dialog._trajectory_expanded

    # ---------------- 事件转发 ----------------
    def _send(self, event_type, param):
        if not callable(self._pet_input):
            return False
        try:
            self._pet_input(event_type, param)
            return True
        except Exception:
            return False

    @staticmethod
    def _safe_call(fn, *args):
        if not callable(fn):
            return None
        try:
            return fn(*args)
        except Exception:
            return None

    def _on_intensity_changed(self, index):
        if self._syncing_intensity or index < 0:
            return
        level = self._intensity_combo.itemData(index)
        if level in iface.INTENSITY_LEVELS:
            self._send(iface.EVENT_PANEL_SET_INTENSITY, {iface.PARAM_LEVEL: level})

    def _on_mode_changed(self, index):
        if self._syncing_mode or index < 0:
            return
        mode = self._mode_combo.itemData(index)
        if mode not in autonomy_mod.BEHAVIOR_MODES:
            return
        callback = self._on_behavior_mode
        if callable(callback):
            self._safe_call(callback, mode)

    def sync_behavior_mode(self, mode):
        """外部（启动/语音指令）切换模式后回填下拉，不触发回调。"""
        target = autonomy_mod.normalize_mode(mode)
        index = self._mode_combo.findData(target)
        if index < 0 or index == self._mode_combo.currentIndex():
            return
        self._syncing_mode = True
        try:
            self._mode_combo.setCurrentIndex(index)
        finally:
            self._syncing_mode = False

    def _on_keymouse_enabled_toggled(self, checked):
        if self._syncing_keymouse:
            return
        self._send(iface.EVENT_PANEL_SET_KEYMOUSE, {iface.PARAM_ENABLED: bool(checked)})
        self._refresh_ui_state()

    def _on_keymouse_privacy_toggled(self, checked):
        if self._syncing_keymouse:
            return
        self._send(iface.EVENT_PANEL_SET_KEYMOUSE, {iface.PARAM_PRIVACY_MODE: bool(checked)})
        self._refresh_ui_state()

    def _on_keyboard_visibility_toggled(self, checked):
        if self._syncing_keymouse:
            return
        self._send(
            iface.EVENT_PANEL_SET_KEYMOUSE,
            {iface.PARAM_SHOW_KEYBOARD: bool(checked)},
        )
        self._refresh_ui_state()

    # ---------------- 状态刷新 ----------------
    def _read_ui_state(self):
        if not callable(self._get_ui_state):
            return None
        try:
            state = self._get_ui_state()
        except Exception:
            return None
        if not isinstance(state, dict):
            return None
        merged = copy.deepcopy(self.DEFAULT_UI_STATE)
        for key, value in state.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                nested = copy.deepcopy(merged[key])
                nested.update(value)
                merged[key] = nested
            else:
                merged[key] = copy.deepcopy(value)
        if not isinstance(merged.get("rules"), list):
            merged["rules"] = copy.deepcopy(self.DEFAULT_UI_STATE["rules"])
        records = merged.get("records")
        if not isinstance(records, dict):
            records = copy.deepcopy(self.DEFAULT_UI_STATE["records"])
        else:
            base = copy.deepcopy(self.DEFAULT_UI_STATE["records"])
            base.update(records)
            records = base
        merged["records"] = records
        return merged

    def _refresh_ui_state(self):
        raw = self._read_ui_state()
        state = raw if raw is not None else copy.deepcopy(self.DEFAULT_UI_STATE)
        self._ui_state = state
        if raw is not None:
            self._update_emotion(state)
        self._update_intimacy(state)
        self._update_life(state)
        self._update_records(state)
        self._update_dialogue(state)
        self._update_rules(state)
        self._update_shop(state)
        self._update_appearance_state(state)
        self._update_keymouse(state)
        self._sync_intensity(state.get("intensity"))
        self._sync_zoom_slider()
        self._sync_llm_state()
        return state

    def _update_emotion(self, state):
        emotion = state.get("emotion")
        if not isinstance(emotion, str) or not emotion:
            emotion = "normal"
        if emotion == self._last_emotion:
            return
        self._last_emotion = emotion
        label = EMOTION_LABELS.get(emotion, emotion)
        self._emotion_label.setText("当前心情：" + label)

    def _update_intimacy(self, state):
        intimacy = state.get("intimacy") if isinstance(state.get("intimacy"), dict) else {}
        try:
            current = float(intimacy.get("current", 0.0))
        except (TypeError, ValueError, OverflowError):
            current = 0.0
        if current != current:
            current = 0.0
        current = max(0.0, min(100.0, current))
        rounded = int(current + 0.5)
        self._intimacy_bar.setRange(0, 100)
        self._intimacy_bar.setValue(rounded)
        self._intimacy_value_label.setText("%d / 100" % rounded)

    def _update_life(self, state):
        life = state.get("life") if isinstance(state.get("life"), dict) else {}
        try:
            health = int(life.get("health", 0))
        except (TypeError, ValueError, OverflowError):
            health = 0
        try:
            health_max = int(life.get("health_max", 100))
        except (TypeError, ValueError, OverflowError):
            health_max = 100
        health_max = max(0, health_max)
        health = max(0, min(health, health_max)) if health_max else 0
        self._health_bar.setRange(0, max(1, health_max))
        self._health_bar.setValue(health if health_max else 0)
        self._health_value_label.setText("%d / %d" % (health, health_max))

        status = str(life.get("status") or iface.STATUS_HEALTHY)
        try:
            coins = int(life.get("revive_coins", 0))
        except (TypeError, ValueError, OverflowError):
            coins = 0
        # 只有伙伴真正进入需要唤醒的状态后，这个温和入口才出现（此前整张卡片都没有相关字样）。
        self._revive_button.setVisible(status == iface.STATUS_FAKEDEAD and coins > 0)

    def _update_records(self, state):
        records = state.get("records") if isinstance(state.get("records"), dict) else {}
        mood = records.get("mood") if isinstance(records.get("mood"), list) else []
        speech = records.get("speech") if isinstance(records.get("speech"), list) else []
        trajectory = records.get("trajectory") if isinstance(records.get("trajectory"), list) else []
        payload = {"mood": mood, "speech": speech, "trajectory": trajectory}
        if payload == self._records_payload:
            return
        self._records_payload = copy.deepcopy(payload)
        self._profile_dialog.set_data(payload)

    def _update_appearance_state(self, state):
        appearance = state.get("appearance") if isinstance(state.get("appearance"), dict) else {}
        skin = appearance.get("skin")
        if isinstance(skin, str) and skin and skin != self._last_skin:
            self._last_skin = skin
            self._refresh_skins()
        headwear = str(appearance.get("headwear") or (state.get("inventory", {}) or {}).get("equipped", {}).get("headwear") or "none")
        accessory = str(appearance.get("accessory") or (state.get("inventory", {}) or {}).get("equipped", {}).get("accessory") or "none")
        self._equipped_label.setText(
            "头饰：%s · 配饰：%s（Q版专用）" % (
                HEADWEAR_LABELS.get(headwear, headwear),
                ACCESSORY_LABELS.get(accessory, accessory),
            )
        )

    def _update_keymouse(self, state):
        keymouse = state.get("keymouse") if isinstance(state.get("keymouse"), dict) else {}
        enabled = bool(keymouse.get("enabled", False))
        # 缺少隐私设置时采取更保护隐私的默认值。
        privacy = bool(keymouse.get("privacy_mode", True))
        show_keyboard = keymouse.get("show_keyboard")
        if not isinstance(show_keyboard, bool):
            show_keyboard = enabled  # 旧状态缺少该字段时跟随键鼠同步总开关
        self._syncing_keymouse = True
        try:
            self._keymouse_enabled_check.setChecked(enabled)
            self._keymouse_privacy_check.setChecked(privacy)
            self._keymouse_privacy_check.setEnabled(enabled)
            self._keyboard_toggle_button.setChecked(show_keyboard)
            self._keyboard_toggle_button.setText("隐藏键盘" if show_keyboard else "显示键盘")
        finally:
            self._syncing_keymouse = False

    # ---------------- 互动强度/缩放 ----------------
    def _sync_intensity(self, level):
        if level not in iface.INTENSITY_LEVELS:
            level = iface.INTENSITY_MEDIUM
        index = self._intensity_combo.findData(level)
        if index < 0 or index == self._intensity_combo.currentIndex():
            return
        self._syncing_intensity = True
        try:
            self._intensity_combo.setCurrentIndex(index)
        finally:
            self._syncing_intensity = False

    def _sync_zoom_slider(self):
        if not callable(self._get_pet_size):
            return
        try:
            size = self._get_pet_size()
        except Exception:
            return
        if isinstance(size, (tuple, list)):
            if not size:
                return
            try:
                value = int(size[0])
            except (TypeError, ValueError):
                return
        elif isinstance(size, (int, float)):
            value = int(size)
        else:
            return
        value = max(ZOOM_MIN, min(ZOOM_MAX, value))
        self._last_zoom_value = value
        if self._zoom_slider.value() != value:
            self._syncing_zoom = True
            try:
                self._zoom_slider.setValue(value)
            finally:
                self._syncing_zoom = False
        self._update_zoom_label(value)

    def _update_zoom_label(self, value):
        try:
            percent = int(round(int(value) * 100.0 / ZOOM_DEFAULT))
        except (TypeError, ValueError):
            percent = 100
        self._zoom_value_label.setText("%d%%" % percent)

    def _on_zoom_slider_changed(self, value):
        self._update_zoom_label(value)
        if self._syncing_zoom:
            return
        previous = self._last_zoom_value
        self._last_zoom_value = int(value)
        if callable(self._on_zoom_set):
            self._safe_call(self._on_zoom_set, int(value))
            return
        if value > previous:
            self._safe_call(self._on_zoom_in)
        elif value < previous:
            self._safe_call(self._on_zoom_out)

    # ---------------- 帧数据 ----------------
    def update_pet_frame(self, frame, sprite=None):
        """主窗口每帧调用（面板可见时）：更新头像立绘、情绪与状态/记录/规则。"""
        self._avatar.set_sprite(sprite)
        if not isinstance(frame, dict):
            return
        emotion = frame.get(iface.KEY_EMOTION)
        if isinstance(emotion, str) and emotion and emotion != self._last_emotion:
            self._last_emotion = emotion
            label = EMOTION_LABELS.get(emotion, emotion)
            self._emotion_label.setText("当前心情：" + label)
        self._refresh_ui_state()

    # ---------------- 形态下拉框 ----------------
    def _on_form_changed(self, index):
        if self._syncing_form or index < 0:
            return
        key = self._form_combo.itemData(index)
        if not key:
            return
        self._safe_call(self._set_form, key)
        # 无论切换成功与否，都以外部当前形态为准回刷，避免下拉与实际不一致。
        self._refresh_forms()

    def _refresh_forms(self):
        if not callable(self._get_form) or not callable(self._set_form):
            self._form_combo.setEnabled(False)
            return
        info = self._safe_call(self._get_form)
        try:
            current, forms = info
        except Exception:
            current, forms = None, []
        self._syncing_form = True
        self._form_combo.clear()
        for key, label in forms:
            self._form_combo.addItem(str(label), key)
        index = self._form_combo.findData(current)
        if index >= 0:
            self._form_combo.setCurrentIndex(index)
        self._syncing_form = False
        self._form_combo.setEnabled(bool(forms))

    def sync_form(self):
        """外部（右键菜单）切换形态后，同步下拉框到当前形态。"""
        self._refresh_forms()

    # ---------------- 皮肤下拉框 ----------------
    def _on_skin_changed(self, index):
        if index < 0:
            return
        name = self._skin_combo.itemData(index)
        if not name:
            return
        if self._safe_call(self._set_skin, name):
            self._last_skin = name
        else:
            self._refresh_skins()

    def _refresh_skins(self):
        skins = self._safe_call(self._get_skin_list) or []
        try:
            skins = [str(name) for name in skins]
        except Exception:
            skins = []

        current = self._last_skin if self._last_skin in skins else (skins[0] if skins else "")
        self._skin_combo.blockSignals(True)
        self._skin_combo.clear()
        for name in skins:
            self._skin_combo.addItem(SKIN_LABELS.get(name, name), name)
        if current:
            index = self._skin_combo.findData(current)
            if index >= 0:
                self._skin_combo.setCurrentIndex(index)
        self._skin_combo.blockSignals(False)

        self._skin_combo.setEnabled(bool(skins))
        if not skins:
            self._skin_combo.addItem("（暂无可用皮肤）", "")
        if current:
            self._last_skin = current

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self._refresh_skins()
        self._refresh_forms()
        self._refresh_ui_state()

    def closeEvent(self, event):  # noqa: N802
        if self._profile_dialog.isVisible():
            self._profile_dialog.close()
        super().closeEvent(event)


def _self_test() -> None:
    """独立自测（offscreen）：新布局、标签页、聊天、记录弹窗、规则折叠。"""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    events = []
    state = copy.deepcopy(ControlPanel.DEFAULT_UI_STATE)
    state["rules"] = [
        {"id": rule["id"], "text": "", "unlocked": False}
        for rule in state.get("rules", [])
    ]
    state["records"] = {
        "mood": [{"time": 100, "emotion": "happy"}],
        "speech": [{"time": 101, "text": "你好"}],
        "trajectory": [{"time": 200 + index, "x": index, "y": -index} for index in range(5)],
    }
    panel = ControlPanel(
        pet_input=lambda event_type, param: events.append((event_type, param)),
        get_skin_list=lambda: ["default", "pink"],
        set_skin=lambda name: name in ("default", "pink"),
        get_ui_state=lambda: copy.deepcopy(state),
        get_pet_size=lambda: (200, 200),
    )
    panel.show()
    app.processEvents()
    assert panel.windowTitle() == APP_NAME
    assert panel._tabs.count() == 4
    assert [panel._tabs.tabText(i).split("（")[0] for i in range(4)] == list(ControlPanel.TAB_TITLES)
    titles = [label.text() for label in panel.findChildren(QLabel)
              if label.objectName() == "CardTitle"]
    assert titles == list(ControlPanel.CARD_TITLES), titles
    panel._profile_button.click()
    app.processEvents()
    assert panel._profile_dialog.isVisible()
    assert panel._trajectory_toggle.text() == "……"
    assert panel._trajectory_list.count() == 3
    panel._trajectory_toggle.click()
    assert panel._trajectory_list.count() == 5
    assert panel._trajectory_toggle.text() == "收起"
    panel._profile_dialog.close()

    panel._chat_input.setPlainText("你好可爱呀")
    panel._submit_local()
    assert events[-1] == (iface.EVENT_PANEL_TALK, {"text": "你好可爱呀"})
    panel.close()
    print("control_panel self-test ok")


if __name__ == "__main__":
    _self_test()
