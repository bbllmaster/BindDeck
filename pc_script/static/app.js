
let installedApps = [];
fetch('/api/installed_apps')
    .then(r => r.json())
    .then(apps => {
        installedApps = apps;
        
        // Populate encApp (Volume Mixer)
        
        // Populate actionValue presets if currently 'app'
        const actType = document.getElementById('actionType');
        if (actType && actType.value === 'app') {
            updateValuePresets();
        }
    })
    .catch(e => console.error(e));

// Override updateValuePresets to use our fetched list if actionType is 'app'
// First, check if updateValuePresets exists.

let config = {};
let currentKey = null;
// Active BLE device for per-device configuration. Empty string means the
// legacy single "Default / All" deck; a value like "A1B2" scopes every config
// save to that specific BindDeck only.
let currentDeviceId = '';

// Attach the active deviceId (and optional force) to an API URL so the server
// scopes the request to that deck.
function deviceUrl(path, force) {
    const q = [];
    if (force) q.push('force=1');
    if (currentDeviceId) q.push('deviceId=' + encodeURIComponent(currentDeviceId));
    return path + (q.length ? '?' + q.join('&') : '');
}

// Build the /api/config URL, attaching the active deviceId so the server
// stores/returns that deck's own config instead of the global one.
function cfgPostUrl(force) {
    return deviceUrl('/api/config', force);
}

document.addEventListener('DOMContentLoaded', () => {
    populateTimezoneSelect();
    const toggle = document.getElementById('testModeToggle');
    if (toggle) {
        toggle.addEventListener('change', (e) => {
            if (e.target.checked) {
                document.body.classList.add('test-mode-active');
            } else {
                document.body.classList.remove('test-mode-active');
            }
        });
    }
});

// Timezones offered in Settings. The value is a POSIX TZ string that the
// firmware hands straight to configTzTime(); DST rules live in it, so the
// clock stays correct year-round instead of drifting with a fixed offset.
const TZ_OPTIONS = [
    ["CET-1CEST,M3.5.0,M10.5.0/3", "Europe — Central European Time (CET/CEST)"],
    ["GMT0BST,M3.5.0/1,M10.5.0", "Europe — London (GMT/BST)"],
    ["EET-2EEST,M3.5.0/3,M10.5.0/4", "Europe — Eastern European Time (EET/EEST)"],
    ["MSK-3", "Europe — Moscow (UTC+3)"],
    ["UTC0", "UTC"],
    ["<-03>3", "America — São Paulo (UTC-3)"],
    ["EST5EDT,M3.2.0,M11.1.0", "America — New York (EST/EDT)"],
    ["CST6CDT,M3.2.0,M11.1.0", "America — Chicago (CST/CDT)"],
    ["MST7MDT,M3.2.0,M11.1.0", "America — Denver (MST/MDT)"],
    ["PST8PDT,M3.2.0,M11.1.0", "America — Los Angeles (PST/PDT)"],
    ["IST-5:30", "Asia — India (UTC+5:30)"],
    ["CST-8", "Asia — China / Singapore / Hong Kong (UTC+8)"],
    ["JST-9", "Asia — Tokyo (UTC+9)"],
    ["KST-9", "Asia — Seoul (UTC+9)"],
    ["AEST-10AEDT,M10.1.0,M4.1.0/3", "Australia — Sydney (AEST/AEDT)"],
    ["NZST-12NZDT,M9.5.0,M4.1.0/3", "Pacific — Auckland (NZST/NZDT)"],
];
const DEFAULT_TZ = "CET-1CEST,M3.5.0,M10.5.0/3";

function populateTimezoneSelect() {
    const sel = document.getElementById('appTimezone');
    if (!sel) return;
    sel.innerHTML = "";
    for (const [posix, label] of TZ_OPTIONS) {
        const opt = document.createElement('option');
        opt.value = posix;
        opt.textContent = label;
        sel.appendChild(opt);
    }
    sel.value = DEFAULT_TZ;
}

const i18n = {
    en: {
        app_title: "BindDeck",
        app_subtitle: "Control Center",
        device_connected: "Device Connected",
        device_disconnected: "Disconnected",
        wifi_panel_title: "WiFi (optional backup)",
        wifi_status_label: "Status",
        wifi_send_btn: "Save and send to device",
        timezone: "Timezone",
        timezone_hint: "Used by the device clock (NTP). Applies after the next Sync to Device.",
        device_settings: "Device Settings",
        oled_anim: "OLED Animation",
        anim_0: "Expanding Waves",
        anim_1: "Flash Notification",
        anim_2: "Minimal Text",
        anim_3: "Waves + Mic Mute",
        anim_4: "Custom Image (.h)",
        anim_default: "Default (from Device Settings)",
        oled_brightness: "OLED Brightness",
        enc_action: "Encoder Action",
        enc_0: "System Volume",
        enc_1: "Zoom (In/Out)",
        enc_2: "Browser Tabs (Prev/Next)",
        enc_3: "Undo / Redo",
        sync: "Sync to Device",
        sync_tooltip: "Send current configuration and colors to the device instantly.",
        control_deck: "BindDeck",
        select_key_hint: "Select a key to configure its action.",
        action: "Action",
        select_key_first: "Select a key first",
        press: "Press",
        hold: "Hold",
        action_type: "Action type",
        action_none: "Native Keyboard (F13-F20)",
        action_app: "Run Program or File",
        action_shortcut: "Complex Keyboard Shortcut",
        action_text: "Auto-Type Text",
        anim_on_press: "Animation on Press",
        value: "Action Configuration",
        value_hint: "Apps: path or name (calc.exe). Shortcuts: use + (CTRL+SHIFT+C).",
        custom_text: "On-Screen Custom Text",
        custom_text_hint: "Optional. Short text to display when button is pressed.",
        save_action: "Save",
        delete_action: "Delete",
        hw_leds: "My build has LED's",
        global_color: "Global Color",
        led_effect: "LED Effect",
        led_solid: "Solid Color",
        led_breath: "Breathing",
        led_rainbow: "Rainbow",
        led_wave: "Wave on Press",
        settings_title: "App Settings",
        theme: "Theme",
        theme_system: "System",
        dark: "Dark",
        light: "Light",
        language: "Language",
        startup: "Start with Windows",
        updates: "Updates",
        check_updates: "Check for Updates",
        close: "Close",
        save: "Save",
        about_title: "Acerca de / About",
        about_tab1: "Sobre la App / About the App",
        about_desc1: "<strong>BindDeck Companion for ESP32</strong><br>Version: 1.0.0<br>Developed with passion for the Maker community.<br><br>This software allows communication, profile assignment and macros with ESP32 based BindDeck devices.",
        about_tab2: "Privacy & Transparency",
        about_desc2: "<li style='margin-bottom: 0.5rem;'>This application runs completely locally on your machine.</li><li style='margin-bottom: 0.5rem;'>It DOES NOT collect, store or transmit keystrokes, passwords, telemetry or personal data to external servers.</li><li style='margin-bottom: 0.5rem;'>Communication is strictly limited to the local connection (USB/Serial/Bluetooth) between your computer and the connected ESP32 device.</li>",
        about_tab3: "Terms & Support",
        about_desc3: "<strong>Disclaimer:</strong><br>This software is provided \"AS IS\", without express or implied warranties of uninterrupted operation or universal hardware compatibility. The developer is not liable for hardware misconfiguration or damages.<br><br><strong>Support & Donations:</strong><br>This application is completely free. If you wish to support the project's maintenance, you can voluntarily do so via the <strong>Sponsor icon at the bottom of the main page</strong>. Donations are symbolic tokens of appreciation and do not constitute a purchase agreement or guaranteed technical support.",
        close_action: "When clicking X",
        close_ask: "Ask me every time",
        close_minimize: "Minimize to System Tray",
        close_quit: "Quit Application",
        close_title: "Close BindDeck?",
        close_desc: "Do you want to minimize the application to the system tray so your macros keep working, or quit entirely?",
        close_remember: "Remember my choice",
        close_minimize_btn: "Minimize to Tray",
        close_quit_btn: "Quit Entirely",
        close_cancel: "Cancel",
        test_mode: "Test Mode",
        footer_developed_by: "Developed by",
        panel_subtitle: "Configuring Switch ",
        sw_legend: "(SW = Switch)",
        btn_pins_title: "Button GPIOs",
        btn_pins_hint: "Assign a GPIO to each physical button. Reserved pins (4, 5, 18, 19, 21, 22) are in use by the encoder, menu button and OLED.",
        pins_reset: "Reset to Default",
        pins_save: "Save",
        new_version: "New firmware version available:",
        update_now: "Update now",
        new_app_version: "New BindDeck app version available:",
        app_update_now: "Update & Restart"
    },
    es: {
        app_title: "BindDeck",
        app_subtitle: "Centro de Control",
        device_connected: "Dispositivo Conectado",
        device_disconnected: "Desconectado",
        wifi_panel_title: "WiFi (copia de seguridad)",
        wifi_status_label: "Estado",
        wifi_send_btn: "Guardar y enviar al dispositivo",
        timezone: "Zona horaria",
        timezone_hint: "La usa el reloj del dispositivo (NTP). Se aplica tras el siguiente Sincronizar Dispositivo.",
        device_settings: "Ajustes del Dispositivo",
        oled_anim: "Animación OLED",
        anim_0: "Ondas Expansivas",
        anim_1: "Notificación Flash",
        anim_2: "Texto Minimalista",
        anim_3: "Ondas + Micrófono Mute",
        anim_4: "Imagen Personalizada (.h)",
        anim_default: "Por defecto (Ajustes)",
        oled_brightness: "Brillo OLED",
        enc_action: "Acción del Encoder",
        enc_0: "Volumen del Sistema",
        enc_1: "Hacer Zoom (+ / -)",
        enc_2: "Pestañas Navegador (Izq/Der)",
        enc_3: "Deshacer / Rehacer",
        sync: "Sincronizar",
        sync_tooltip: "Envía la configuración y colores actuales al dispositivo al instante.",
        control_deck: "BindDeck",
        select_key_hint: "Selecciona una tecla para configurarla.",
        action: "Acción",
        select_key_first: "Selecciona una tecla primero",
        press: "Pulsar",
        hold: "Mantener",
        action_type: "Tipo de acción",
        action_none: "Teclado Nativo (F13-F20)",
        action_app: "Ejecutar Programa o Archivo",
        action_shortcut: "Atajo de Teclado Múltiple",
        action_text: "Escribir Texto Automático",
        anim_on_press: "Animación al Pulsar",
        value: "Configuración de la Acción",
        value_hint: "Programas: ruta o nombre (ej. calc.exe). Atajos: unir con + (ej. CTRL+SHIFT+C).",
        custom_text: "Texto Personalizado en Pantalla",
        custom_text_hint: "Opcional. Texto breve a mostrar cuando se pulsa el botón.",
        save_action: "Guardar",
        delete_action: "Borrar",
        hw_leds: "Mi dispositivo tiene LED's",
        global_color: "Color Global",
        led_effect: "Efecto LED",
        led_solid: "Color Fijo",
        led_breath: "Respiración",
        led_rainbow: "Arcoíris",
        led_wave: "Onda al Pulsar",
        settings_title: "Ajustes de la App",
        theme: "Tema",
        theme_system: "Según el sistema",
        dark: "Oscuro",
        light: "Claro",
        language: "Idioma",
        startup: "Iniciar con Windows",
        updates: "Actualizaciones",
        check_updates: "Comprobar Actualizaciones",
        close: "Cerrar",
        save: "Guardar",
        about_title: "Acerca de / About",
        about_tab1: "Sobre la App",
        about_desc1: "<strong>BindDeck Companion for ESP32</strong><br>Versión: 1.0.0<br>Desarrollado con pasión para la comunidad Maker.<br><br>Este software permite la comunicación, asignación de perfiles y macros con dispositivos BindDeck basados en microcontroladores ESP32.",
        about_tab2: "Privacidad y Transparencia",
        about_desc2: "<li style='margin-bottom: 0.5rem;'>Esta aplicación funciona de forma completamente local en tu equipo.</li><li style='margin-bottom: 0.5rem;'>NO recopila, almacena ni transmite pulsaciones de teclas, contraseñas, telemetría ni datos personales a servidores externos.</li><li style='margin-bottom: 0.5rem;'>La comunicación se limita exclusivamente a la conexión local (USB/Serial/Bluetooth) entre tu ordenador y el dispositivo ESP32 conectado.</li>",
        about_tab3: "Términos y Soporte",
        about_desc3: "<strong>Descargo de Responsabilidad (Disclaimer):</strong><br>Este software se distribuye \"tal cual\" (AS IS), sin garantías explícitas ni implícitas de funcionamiento ininterrumpido o compatibilidad universal con todos los entornos de hardware. El desarrollador no se hace responsable de configuraciones erróneas en el hardware o pérdidas derivadas de su uso.<br><br><strong>Apoyo y Donaciones:</strong><br>El uso de esta aplicación es completamente gratuito. Si deseas apoyar el mantenimiento del proyecto, puedes hacerlo de forma voluntaria a través del <strong>icono de Sponsor que hay al pie de la ventana principal</strong>. Las donaciones son muestras simbólicas de agradecimiento y no constituyen un contrato de compra-venta ni servicio de asistencia técnica garantizada.",
        close_action: "Al pulsar la X",
        close_ask: "Preguntarme cada vez",
        close_minimize: "Minimizar a la Bandeja (Fondo)",
        close_quit: "Cerrar Aplicación",
        close_title: "¿Cerrar BindDeck?",
        close_desc: "¿Deseas minimizar la aplicación a la bandeja del sistema para que tus macros sigan funcionando, o cerrarla completamente?",
        close_remember: "Recordar mi decisión",
        close_minimize_btn: "Minimizar a la Bandeja",
        close_quit_btn: "Cerrar Completamente",
        close_cancel: "Cancelar",
        test_mode: "Modo Prueba",
        footer_developed_by: "Desarrollado por",
        panel_subtitle: "Configuración Switch ",
        sw_legend: "(SW = Interruptor)",
        btn_pins_title: "GPIOs de los Botones",
        btn_pins_hint: "Asigna un GPIO a cada botón físico. Los pins reservados (4, 5, 18, 19, 21, 22) están en uso por el encoder, el botón menú y el OLED.",
        pins_reset: "Restablecer",
        pins_save: "Guardar",
        new_version: "Nueva versión de firmware disponible:",
        update_now: "Actualizar ahora",
        new_app_version: "Nueva versión de la app BindDeck disponible:",
        app_update_now: "Actualizar y reiniciar"
    },
    zh: {
        app_title: "BindDeck",
        app_subtitle: "控制中心",
        device_connected: "设备已连接",
        device_disconnected: "未连接",
        wifi_panel_title: "WiFi（可选备份）",
        wifi_status_label: "状态",
        wifi_send_btn: "保存并发送到设备",
        timezone: "时区",
        timezone_hint: "设备时钟（NTP）使用。点击「同步到设备」后生效。",
        device_settings: "设备设置",
        oled_anim: "OLED 动画",
        anim_0: "扩展波纹",
        anim_1: "闪烁通知",
        anim_2: "极简文字",
        anim_3: "波纹 + 静音麦克风",
        anim_4: "自定义图片 (.h)",
        anim_default: "默认（设备设置）",
        oled_brightness: "OLED 亮度",
        enc_action: "编码器动作",
        enc_0: "系统音量",
        enc_1: "缩放（放大/缩小）",
        enc_2: "浏览器标签（上一个/下一个）",
        enc_3: "撤销 / 重做",
        sync: "同步到设备",
        sync_tooltip: "立即将当前配置和颜色发送到设备。",
        control_deck: "BindDeck",
        select_key_hint: "选择一个按键来配置其动作。",
        action: "动作",
        select_key_first: "请先选择一个按键",
        press: "按下",
        hold: "长按",
        action_type: "动作类型",
        action_none: "原生键盘（F13-F20）",
        action_app: "运行程序或文件",
        action_shortcut: "复杂键盘快捷键",
        action_text: "自动输入文本",
        anim_on_press: "按下时动画",
        value: "动作配置",
        value_hint: "程序：路径或名称（如 calc.exe）。快捷键：用 + 连接（如 CTRL+SHIFT+C）。",
        custom_text: "屏幕自定义文字",
        custom_text_hint: "可选。按下按键时显示的简短文字。",
        save_action: "保存",
        delete_action: "删除",
        hw_leds: "我的设备有 LED",
        global_color: "全局颜色",
        led_effect: "LED 效果",
        led_solid: "固定颜色",
        led_breath: "呼吸",
        led_rainbow: "彩虹",
        led_wave: "按下时波浪",
        settings_title: "应用设置",
        theme: "主题",
        theme_system: "跟随系统",
        dark: "深色",
        light: "浅色",
        language: "语言",
        startup: "随 Windows 启动",
        updates: "更新",
        check_updates: "检查更新",
        close: "关闭",
        save: "保存",
        about_title: "关于 / Acerca de",
        about_tab1: "关于应用",
        about_desc1: "<strong>BindDeck Companion for ESP32</strong><br>版本: 1.0.0<br>以热情为 Maker 社区开发。<br><br>此软件支持与基于 ESP32 的 BindDeck 设备进行通信、配置文件分配和宏操作。",
        about_tab2: "隐私与透明度",
        about_desc2: "<li style='margin-bottom: 0.5rem;'>此应用程序完全在您的本机上运行。</li><li style='margin-bottom: 0.5rem;'>它不会收集、存储或向外部服务器传输按键、密码、遥测或个人数据。</li><li style='margin-bottom: 0.5rem;'>通信仅限于您的计算机与已连接的 ESP32 设备之间的本地连接（USB/串口/蓝牙）。</li>",
        about_tab3: "条款与支持",
        about_desc3: "<strong>免责声明：</strong><br>本软件按\"原样\"提供，不保证无中断运行或与所有硬件环境的兼容性。开发者不承担硬件配置错误或损害的责任。<br><br><strong>支持与捐赠：</strong><br>本应用完全免费。如果您希望支持项目的维护，可以自愿通过<strong>主页面底部的赞助图标</strong>进行捐赠。捐赠是感激的象征性表示，不构成购买协议或保证的技术支持。",
        close_action: "点击 X 时",
        close_ask: "每次都问我",
        close_minimize: "最小化到系统托盘",
        close_quit: "退出应用",
        close_title: "关闭 BindDeck？",
        close_desc: "您想将应用最小化到系统托盘以让宏继续运行，还是完全退出？",
        close_remember: "记住我的选择",
        close_minimize_btn: "最小化到托盘",
        close_quit_btn: "完全退出",
        close_cancel: "取消",
        test_mode: "测试模式",
        footer_developed_by: "由 开发",
        panel_subtitle: "配置按键 ",
        sw_legend: "(SW = 开关)",
        btn_pins_title: "按键 GPIO",
        btn_pins_hint: "为每个物理按键分配一个 GPIO。保留引脚（4、5、18、19、21、22）已被编码器、菜单键和 OLED 占用。",
        pins_reset: "恢复默认",
        pins_save: "保存",
        new_version: "新固件版本可用：",
        update_now: "立即更新",
        new_app_version: "新 BindDeck 应用版本可用：",
        app_update_now: "更新并重启"
    }
};

function applyLanguage(lang) {
    const dict = i18n[lang] || i18n['en'];
    document.querySelectorAll('[data-i18n]').forEach(el => {
        const key = el.getAttribute('data-i18n');
        if (dict[key]) {
            el.innerHTML = dict[key];
        }
    });
    const syncBtn = document.getElementById('btn-sync-header');
    if (syncBtn && dict['sync_tooltip']) {
        syncBtn.title = dict['sync_tooltip'];
    }
    updatePinsHint();
}

// THEME (dark / light / system)
const systemThemeQuery = window.matchMedia('(prefers-color-scheme: dark)');
let currentThemeSetting = 'dark';

function applyResolvedTheme(isDark) {
    document.body.classList.toggle('light-theme', !isDark);
}

function applyTheme(theme) {
    currentThemeSetting = theme;
    if (theme === 'system') {
        applyResolvedTheme(systemThemeQuery.matches);
    } else {
        applyResolvedTheme(theme !== 'light');
    }
}

// While "system" is selected, follow OS theme changes live without needing a reload/save.
systemThemeQuery.addEventListener('change', (e) => {
    if (currentThemeSetting === 'system') applyResolvedTheme(e.matches);
});

function updatePresets(type) {
    const btnBrowse = document.getElementById('btn-browse');
    if (btnBrowse) {
        btnBrowse.style.display = (type === 'app') ? 'flex' : 'none';
    }
    
    const datalist = document.getElementById('valuePresets');
    if (!datalist) return;
    datalist.innerHTML = '';
    
    let presets = [];
    if (type === 'app') {
        presets = ['calc.exe', 'notepad.exe', 'explorer.exe', 'mspaint.exe', 'spotify.exe'];
    } else if (type === 'shortcut') {
        presets = ['ctrl+c', 'ctrl+v', 'ctrl+x', 'alt+tab', 'alt+f4', 'win+d', 'play/pause media', 'volume mute', 'next track'];
    } else if (type === 'text') {
        presets = ['Hello World', 'johndoe@email.com', 'npm run dev', 'git status'];
    }
    
    presets.forEach(p => {
        const opt = document.createElement('option');
        opt.value = p;
        datalist.appendChild(opt);
    });
}

async function fetchConfig() {
    try {
        const url = '/api/config?t=' + new Date().getTime() +
            (currentDeviceId ? '&deviceId=' + encodeURIComponent(currentDeviceId) : '');
        const res = await fetch(url);
        const data = await res.json();
        if (currentDeviceId) {
            // Scope the loaded deck's esp32/keys onto the in-memory config so
            // the form shows that deck's mappings while app settings stay
            // global. App settings aren't per-device.
            config.esp32 = Object.assign({}, config.esp32, data.esp32 || {});
            config.keys = Object.assign({}, config.keys, data.keys || {});
        } else {
            config = data;
        }
        
        if (config.esp32) {
            document.getElementById('animMode').value = config.esp32.animMode || 0;
            document.getElementById('encMode').value = config.esp32.encMode || 0;

    if (document.getElementById('encMode')) {
        if (document.getElementById('encAppContainer')) document.getElementById('encAppContainer').style.display = (document.getElementById('encMode').value == 5) ? 'block' : 'none';
    }

            if (document.getElementById('encApp')) document.getElementById('encApp').value = config.esp32.encApp || '';

    const encModeSelect = document.getElementById('encMode');
    if (encModeSelect) {
        
        
    
    
    }

            if (config.esp32.brightness !== undefined) {
                const bVal = Math.round((config.esp32.brightness / 255) * 100);
                document.getElementById('oledBrightness').value = bVal;
                const valSpan = document.getElementById('brightness-val');
                if(valSpan) valSpan.innerText = bVal + '%';
            }
            if (config.esp32.hwLeds !== undefined) {
                document.getElementById('hwHasLeds').checked = config.esp32.hwLeds;
                document.getElementById('ledColorPicker').style.display = config.esp32.hwLeds ? 'flex' : 'none';
            }
            if (config.esp32.ledColor) {
                document.getElementById('globalLedColor').value = config.esp32.ledColor;
            }
            if (config.esp32.ledEffect !== undefined) {
                document.getElementById('ledEffect').value = config.esp32.ledEffect;
            }
            if (config.esp32.pins) {
                renderPinGrid(config.esp32.pins);
            }
        }
        
        try {
            const verRes = await fetch('/api/version');
            const verData = await verRes.json();
            const ver = verData.version;
            i18n.en.about_desc1 = i18n.en.about_desc1.replace(/1\.0\.0/g, ver);
            i18n.es.about_desc1 = i18n.es.about_desc1.replace(/1\.0\.0/g, ver);
            i18n.zh.about_desc1 = i18n.zh.about_desc1.replace(/1\.0\.0/g, ver);
            const elVer = document.getElementById('current-version-text');
            if (elVer) elVer.innerText = ver;
        } catch(e) {}
        
        if (config.app) {
            document.getElementById('appTheme').value = config.app.theme || 'dark';
            document.getElementById('appLang').value = config.app.lang || 'en';
            document.getElementById('appStartup').checked = config.app.startup || false;
            document.getElementById('closeMode').value = config.app.closeMode || 'ask';

            // Sleep settings (esp32 section)
            const sleepEl = document.getElementById('appSleep');
            if (sleepEl) sleepEl.checked = config.esp32 ? (config.esp32.sleepEnabled !== false) : true;
            const sleepTimeoutEl = document.getElementById('appSleepTimeout');
            if (sleepTimeoutEl) sleepTimeoutEl.value = config.esp32 ? (config.esp32.sleepTimeout || 5) : 5;

            // Device clock timezone. Keep an unknown value selectable instead of
            // silently blanking it, so it can still be re-sent.
            const tzEl = document.getElementById('appTimezone');
            if (tzEl) {
                const tz = (config.esp32 && config.esp32.tz) || DEFAULT_TZ;
                if (!Array.from(tzEl.options).some(o => o.value === tz)) {
                    const opt = document.createElement('option');
                    opt.value = tz;
                    opt.textContent = tz;
                    tzEl.appendChild(opt);
                }
                tzEl.value = tz;
            }
            
            applyTheme(config.app.theme || 'dark');
            applyLanguage(config.app.lang || 'en');
            
            if (config.app.tutorialSeen === undefined || config.app.tutorialSeen === false) {
                currentTutorialStep = 0;
                showTutorialStep(0);
            }
        }
        
        // Load chip-specific pin rules (defaults / reserved / hint) and refresh
        // the pin editor + selectors for the selected device type.
        await loadDeviceProfile();
        
        updateButtonLabels();
    } catch (e) {
        console.error("Error fetching config", e);
    }
}

// ---- Multi-device support (WS-268) ---------------------------------------
// Populate the device selector with every BindDeck found by a BLE scan and,
// separately, the currently connected ones, marking each with a connection
// dot. Keeps the user's current selection; does not switch devices on its own.
async function scanDevices() {
    const sel = document.getElementById('deviceSelector');
    const status = document.getElementById('device-scan-status');
    if (!sel) return;
    const prev = currentDeviceId || sel.value || '';
    try {
        const [foundRes, statusRes] = await Promise.all([
            fetch('/api/ble_devices?t=' + new Date().getTime()),
            fetch('/api/ble_status?t=' + new Date().getTime())
        ]);
        const found = (await foundRes.json()).devices || [];
        const linked = (await statusRes.json()).devices || [];

        // Merge both lists (they now come from the same live snapshot) and
        // de-duplicate by dev_id, falling back to the address for legacy /
        // unnamed decks.
        const all = [];
        const seenKeys = new Set();
        for (const d of [...found, ...linked]) {
            if (!d) continue;
            const key = d.dev_id || d.address || '';
            if (seenKeys.has(key)) continue;
            seenKeys.add(key);
            all.push(d);
        }
        const legacyConnected = all.some(d => !d.dev_id && d.connected);
        const live = all.filter(d => d.connected).length;

        // Option 0 is the legacy / global scope. A legacy "BindDeck" deck has
        // no dev_id, so it is configured through this entry.
        const opts = [{ value: '', label: 'Default / All' + (legacyConnected ? ' (connected)' : ''), connected: legacyConnected }];
        for (const d of all) {
            if (!d.dev_id) continue;
            opts.push({ value: d.dev_id, label: d.name || ('BindDeck-' + d.dev_id), connected: !!d.connected });
        }

        sel.innerHTML = '';
        for (const o of opts) {
            const el = document.createElement('option');
            el.value = o.value;
            el.textContent = o.label + (o.connected ? '  ●' : '');
            sel.appendChild(el);
        }
        // Restore the active selection (value may have been set by onDeviceSelect).
        sel.value = currentDeviceId || prev || '';

        const n = all.filter(d => d.dev_id).length;
        if (status) {
            status.innerHTML = n
                ? `<span class="dot${live ? '' : ' off'}"></span>${n} deck${n > 1 ? 's' : ''}${live ? `, ${live} connected` : ''}`
                : 'Scanning for BindDecks… (config link offline)';
        }
    } catch (e) {
        if (status) status.innerText = 'Scan unavailable';
        console.error('scanDevices:', e);
    }
}

// Switch the config scope to the chosen deck and reload its settings.
function onDeviceSelect() {
    const sel = document.getElementById('deviceSelector');
    if (!sel) return;
    currentDeviceId = sel.value || '';
    fetchConfig();
}

// Keep the device list fresh while the app is open.
setInterval(() => { scanDevices(); }, 8000);
document.addEventListener('DOMContentLoaded', () => { scanDevices(); });

async function loadDeviceProfile() {
    try {
        const dt = (config.app && config.app.deviceType) || 'esp32';
        const res = await fetch('/api/device_profile?t=' + new Date().getTime());
        const prof = await res.json();
        ACTIVE_PROFILE = {
            deviceType: prof.deviceType || dt,
            allowed_pins: prof.allowed_pins,   // null or array
            reserved: prof.reserved || [4,5,18,19,21,22],
            default_pins: prof.default_pins || [13,12,14,27,32,33,25,26],
            hint: prof.hint || ''
        };
        updatePinsHint();
        // If the currently stored pins are invalid for this chip, fall back to
        // the chip's defaults so we never push an impossible GPIO set.
        const pins = config.esp32 && config.esp32.pins;
        if (!pins || !validatePins(pins)) {
            if (!config.esp32) config.esp32 = {};
            config.esp32.pins = ACTIVE_PROFILE.default_pins.slice();
            renderPinGrid(config.esp32.pins);
        }
        const chipSel = document.getElementById('deviceChip');
        if (chipSel) chipSel.value = ACTIVE_PROFILE.deviceType;
        const connSel = document.getElementById('deviceConnection');
        if (connSel && config.app) connSel.value = config.app.connection_type || 'usb';
    } catch (e) {
        console.error('loadDeviceProfile:', e);
    }
}

function updatePinsHint() {
    const el = document.getElementById('pins-hint');
    if (el && ACTIVE_PROFILE.hint) el.textContent = ACTIVE_PROFILE.hint;
}

function updateButtonLabels() {
    if (!config.keys) return;
    document.querySelectorAll('.keycap').forEach(btn => {
        const key = btn.getAttribute('data-key');
        const keyConf = config.keys[key];
        if (keyConf && keyConf.type !== 'none') {
            btn.classList.add('has-action');
        } else {
            btn.classList.remove('has-action');
        }
    });
}

function playOledPreview(animMode, localOnly = false) {
    if (!localOnly) fetch('/api/preview/' + animMode).catch(e => console.error(e));
    
    const idle = document.getElementById('oled-idle');
    const layer = document.getElementById('oled-anim-layer');
    if(!idle || !layer) return;
    
    idle.style.display = 'none';
    layer.style.display = 'flex';
    layer.className = 'oled-anim-layer'; 
    layer.innerHTML = '';
    
    if (animMode == 0) {
        layer.classList.add('preview-wave');
        layer.innerHTML = '<span>BTN</span>';
    } else if (animMode == 1) {
        layer.classList.add('preview-flash');
        layer.innerHTML = '<span style="color:black;">FLASH</span>';
    } else if (animMode == 2) {
        layer.classList.add('preview-text');
        layer.innerHTML = '<span>HIT</span>';
    } else if (animMode == 3) {
        layer.classList.add('preview-wave');
        layer.innerHTML = '<span style="color: #ef4444; font-weight: bold; background: black; padding: 2px 4px; border: 1px solid #ef4444; border-radius: 4px; z-index: 10;">MUTED</span>';
    }
    
    const duration = (animMode == 2) ? 800 : 800;
    
    setTimeout(() => {
        layer.style.display = 'none';
        idle.style.display = 'block';
    }, duration);
}

// Active device profile (chip-specific pin rules), populated from
// /api/device_profile once config loads. Falls back to classic ESP32 until then.
let ACTIVE_PROFILE = {
    deviceType: 'esp32',
    allowed_pins: null,                 // null => any 0-39 except reserved
    reserved: [4,5,18,19,21,22],
    default_pins: [13,12,14,27,32,33,25,26],
    hint: 'Reserved: 4, 5 (OLED), 18, 19 (UART), 21 (encoder DT), 22 (encoder CLK).'
};

function renderPinGrid(pins) {
    const grid = document.getElementById('pins-grid');
    if (!grid) return;
    grid.innerHTML = '';
    for (let i = 0; i < 8; i++) {
        const cell = document.createElement('div');
        cell.style.display = 'flex';
        cell.style.flexDirection = 'column';
        cell.style.alignItems = 'center';
        cell.style.gap = '2px';
        cell.style.padding = '4px 6px';
        cell.style.background = 'var(--bg-input)';
        cell.style.borderRadius = '6px';
        cell.style.border = '1px solid var(--border)';

        const label = document.createElement('span');
        label.style.fontSize = '0.65rem';
        label.style.color = 'var(--text-muted)';
        label.style.lineHeight = '1';
        label.innerText = 'BTN ' + (i + 1);

        const input = document.createElement('input');
        input.type = 'number';
        input.min = '0';
        const maxPin = ACTIVE_PROFILE.allowed_pins
            ? Math.max.apply(null, ACTIVE_PROFILE.allowed_pins)
            : 39;
        input.max = String(maxPin);
        input.value = pins[i];
        input.style.width = '52px';
        input.style.padding = '3px 4px';
        input.style.textAlign = 'center';
        input.style.fontSize = '0.85rem';
        input.style.borderRadius = '4px';
        input.style.border = '1px solid var(--border)';
        input.style.background = 'var(--bg-body)';
        input.style.color = 'var(--text-main)';
        input.id = 'pin-' + i;

        cell.appendChild(label);
        cell.appendChild(input);
        grid.appendChild(cell);
    }
}

function readPinGrid() {
    const pins = [];
    for (let i = 0; i < 8; i++) {
        const el = document.getElementById('pin-' + i);
        pins.push(el ? parseInt(el.value) || 0 : 0);
    }
    return pins;
}

function validatePins(pins) {
    if (!pins || pins.length !== 8) return null;
    const seen = new Set();
    const reserved = new Set(ACTIVE_PROFILE.reserved);
    const allowed = ACTIVE_PROFILE.allowed_pins;
    for (const p of pins) {
        if (isNaN(p)) return null;
        if (allowed && allowed.indexOf(p) === -1) return null;       // explicit allowed set (e.g. C3)
        if (!allowed && (p < 0 || p > 39 || reserved.has(p))) return null;
        if (seen.has(p)) return null;
        seen.add(p);
    }
    return pins;
}

function showPinsError(msg) {
    const el = document.getElementById('pins-error');
    if (el) { el.innerText = msg; el.style.display = 'block'; }
}

function clearPinsError() {
    const el = document.getElementById('pins-error');
    if (el) el.style.display = 'none';
}

async function saveButtonPins() {
    const pins = readPinGrid();
    const valid = validatePins(pins);
    if (!valid) {
        const reserved = (ACTIVE_PROFILE.reserved || []).join(',');
        showPinsError(`Invalid pin assignment for ${ACTIVE_PROFILE.deviceType || 'this chip'}: avoid reserved pins (${reserved}) and duplicates.`);
        return false;
    }
    clearPinsError();
    if (!config.esp32) config.esp32 = {};
    config.esp32.pins = valid;
    const btn = document.getElementById('btn-pins-save');
    const orig = btn ? btn.innerText : '';
    if (btn) { btn.innerText = 'Applying...'; btn.disabled = true; }
    try {
        // 1) Persist the choice. A normal config save never sends CFG:PINS.
        await fetch(cfgPostUrl(false), {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(config)
        });
        // 2) Explicitly apply the pins - the ONLY path that sends CFG:PINS.
        //    The server validates against the chip the device reports.
        const res = await fetch(deviceUrl('/api/sync_pins'), { method: 'POST' });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.success) {
            showPinsError(data.error || 'Device rejected the pin set.');
            if (btn) { btn.innerText = orig; btn.disabled = false; }
            return false;
        }
        if (btn) {
            btn.innerText = 'Applied';
            setTimeout(() => { btn.innerText = orig; btn.disabled = false; }, 1500);
        }
        return true;
    } catch (e) {
        console.error('saveButtonPins:', e);
        if (btn) { btn.innerText = orig; btn.disabled = false; }
        showPinsError('Failed to apply pins.');
        return false;
    }
}

function resetButtonPins() {
    renderPinGrid(ACTIVE_PROFILE.default_pins);
    clearPinsError();
}

async function persistConfig() {
    try {
        await fetch(cfgPostUrl(false), {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(config)
        });
    } catch (e) { console.error('persistConfig:', e); }
}

async function onDeviceChipChange() {
    const sel = document.getElementById('deviceChip');
    if (!sel) return;
    if (!config.app) config.app = {};
    config.app.deviceType = sel.value;
    // Re-resolve pin rules for the new chip; loadDeviceProfile resets the pin
    // set to the chip default if the current pins are invalid for it.
    await loadDeviceProfile();
    await persistConfig();   // POST pushes the (possibly reset) config + CFG to device
    const t = sel.value;
    sel.title = "Saved: " + t;
    setTimeout(() => { sel.title = ''; }, 1500);
}

async function onDeviceConnectionChange() {
    const sel = document.getElementById('deviceConnection');
    if (!sel) return;
    if (!config.app) config.app = {};
    config.app.connection_type = sel.value;
    await persistConfig();
}

async function saveSettings(silent = false, force = false) {
    if (currentKey) {
        config.keys[currentKey] = {
            type: document.getElementById('actionType').value,
            value: document.getElementById('actionValue').value,
            anim: parseInt(document.getElementById('keyAnim').value),
            dispText: document.getElementById('dispText').value.substring(0, 15)
        };
    }
    
    if (!config.esp32) config.esp32 = {};
    config.esp32.animMode = parseInt(document.getElementById('animMode').value);
    config.esp32.encMode = parseInt(document.getElementById('encMode').value);
    if (document.getElementById('encApp')) config.esp32.encApp = document.getElementById('encApp').value;
    config.esp32.brightness = Math.round((parseInt(document.getElementById('oledBrightness').value) / 100) * 255);
    config.esp32.hwLeds = document.getElementById('hwHasLeds').checked;
    config.esp32.ledColor = document.getElementById('globalLedColor').value;
    config.esp32.ledEffect = parseInt(document.getElementById('ledEffect').value);
    config.esp32.pins = readPinGrid();
    config.esp32.sleepEnabled = document.getElementById('appSleep').checked;
    config.esp32.sleepTimeout = parseInt(document.getElementById('appSleepTimeout').value);
    const tzSelect = document.getElementById('appTimezone');
    if (tzSelect && tzSelect.value) config.esp32.tz = tzSelect.value;

    if (!config.app) config.app = {};
    config.app.theme = document.getElementById('appTheme').value;
    config.app.lang = document.getElementById('appLang').value;
    config.app.startup = document.getElementById('appStartup').checked;
    config.app.closeMode = document.getElementById('closeMode').value;

    try {
        // force=true (the header "Sync to Device" button) makes the server push
        // the whole config, not just the values that changed on disk - so a
        // setting that never reached the device can always be re-sent. Same
        // short-circuit that saveButtonPins works around via /api/sync_pins.
        await fetch(cfgPostUrl(force), {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(config)
        });
        
        updateButtonLabels();
        
        if (!silent) {
            const saveBtn = document.getElementById('btn-save');
            if (saveBtn) {
                const originalText = saveBtn.innerText;
                saveBtn.innerText = "Saved";
                setTimeout(() => saveBtn.innerText = originalText, 1500);
            }
            const saveSettingsBtn = document.getElementById('btn-sync-header');
            if (saveSettingsBtn) {
                saveSettingsBtn.style.color = "#22c55e";
                setTimeout(() => saveSettingsBtn.style.color = "var(--text-main)", 1500);
            }
        }
    } catch (e) {
        alert("Error saving configuration.");
    }
}

// UI EVENTS

let previewVolume = 50;
let volHideTimeout;

function playOledVolume(delta) {
    previewVolume += delta * 5;
    if (previewVolume > 100) previewVolume = 100;
    if (previewVolume < 0) previewVolume = 0;

    const idle = document.getElementById('oled-idle');
    const layer = document.getElementById('oled-anim-layer');
    if(!idle || !layer) return;
    
    idle.style.display = 'none';
    layer.style.display = 'flex';
    layer.className = 'oled-anim-layer';
    
    layer.innerHTML = `<div style="width: 80%; text-align: center;">
        <div style="font-size: 10px; color: #fff; margin-bottom: 2px;">VOLUMEN</div>
        <div style="width: 100%; height: 10px; border: 1px solid #fff; border-radius: 2px; padding: 1px; box-sizing: border-box; display: flex; align-items: stretch;">
            <div style="width: ${previewVolume}%; background: #fff; transition: width 0.1s;"></div>
        </div>
    </div>`;

    clearTimeout(volHideTimeout);
    volHideTimeout = setTimeout(() => {
        layer.style.display = 'none';
        idle.style.display = 'block';
    }, 1500);
}

function simulateAction(id) {
    fetch('/api/simulate', { 
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: id })
    }).catch(e => console.error(e));
}

function simulateCurrentKey() {
    if(!currentKey) return;
    const keyIndex = parseInt(currentKey) - 13;
    simulateAction(keyIndex);
}

document.querySelectorAll('.keycap').forEach(btn => {
    btn.addEventListener('click', (e) => {
        if (currentKey) {
            // Save the currently edited key before switching
            if (!config.keys) config.keys = {};
            config.keys[currentKey] = {
                type: document.getElementById('actionType').value,
                value: document.getElementById('actionValue').value,
                anim: parseInt(document.getElementById('keyAnim').value),
                dispText: document.getElementById('dispText').value.substring(0, 15)
            };
        }
        
        document.querySelectorAll('.keycap').forEach(b => b.classList.remove('active-edit'));
        btn.classList.add('active-edit');
        
        currentKey = btn.getAttribute('data-key');
        const keyConfig = config.keys[currentKey] || {type: 'none', value: '', anim: -1, dispText: ''};
        
        const panel = document.getElementById('config-panel');
        panel.style.opacity = '1';
        panel.style.pointerEvents = 'auto';
        
        const swNumber = btn.innerText.includes('SW') ? btn.innerText.split(' ')[1] : 'Encoder';
        const lang = document.getElementById('appLang').value || 'en';
        const prefix = (i18n[lang] && i18n[lang].panel_subtitle) ? i18n[lang].panel_subtitle : 'Configuring Switch ';
        document.getElementById('panel-subtitle').innerText = `${prefix}${swNumber} (F${currentKey})`;
        
        document.getElementById('actionType').value = keyConfig.type;
        updatePresets(keyConfig.type);
        document.getElementById('actionValue').value = keyConfig.value;
        document.getElementById('dispText').value = keyConfig.dispText || '';
        document.getElementById('keyAnim').value = keyConfig.anim !== undefined ? keyConfig.anim : -1;
    });
});

document.getElementById('actionType').addEventListener('change', (e) => {
    updatePresets(e.target.value);
    const actIn = document.getElementById('actionValue');
    const actLst = document.getElementById('valueAcList');
    if (e.target.value === 'app' && actIn && actLst) {
        actIn.focus();
        updateAcList(actIn, actLst, 'action');
    } else if (actLst) {
        actLst.style.display = 'none';
    }
});

document.getElementById('btn-save').addEventListener('click', () => saveSettings(false));

document.getElementById('btn-browse').addEventListener('click', async () => {
    try {
        const res = await fetch('/api/browse');
        const data = await res.json();
        if (data.path) {
            document.getElementById('actionValue').value = data.path;
        }
    } catch (e) {
        console.error("Error browsing file:", e);
    }
});

document.getElementById('btn-delete').addEventListener('click', () => {
    if (!currentKey) return;
    
    document.getElementById('actionType').value = 'none';
    document.getElementById('actionValue').value = '';
    document.getElementById('keyAnim').value = '-1';
    
    saveSettings(true);
    
    const delBtn = document.getElementById('btn-delete');
    const originalText = delBtn.innerText;
    delBtn.innerText = i18n[document.getElementById('appLang').value || 'en'].delete_action + "...";
    setTimeout(() => delBtn.innerText = originalText, 1000);
});

document.getElementById('btn-sync-header').addEventListener('click', () => saveSettings(false, true));

// Panel Drag and Drop
const panels = document.querySelectorAll('.main-layout > .panel');
panels.forEach(panel => {
    const handle = panel.querySelector('.drag-handle');
    if(handle) {
        handle.addEventListener('mousedown', () => panel.setAttribute('draggable', 'true'));
        handle.addEventListener('mouseup', () => panel.removeAttribute('draggable'));
    }
    
    panel.addEventListener('dragstart', (e) => {
        panel.classList.add('dragging');
        e.dataTransfer.effectAllowed = 'move';
    });
    
    panel.addEventListener('dragend', () => {
        panel.classList.remove('dragging');
        panel.removeAttribute('draggable');
    });
});

const layout = document.querySelector('.main-layout');
layout.addEventListener('dragover', (e) => {
    e.preventDefault();
    const draggingPanel = document.querySelector('.dragging');
    if (!draggingPanel) return;
    
    const siblings = [...layout.querySelectorAll('.panel:not(.dragging)')];
    const nextSibling = siblings.find(sibling => {
        const box = sibling.getBoundingClientRect();
        const offset = e.clientX - box.left - box.width / 2;
        return offset < 0;
    });
    
    if (nextSibling) {
        layout.insertBefore(draggingPanel, nextSibling);
    } else {
        layout.appendChild(draggingPanel);
    }
});

document.getElementById('hwHasLeds').addEventListener('change', (e) => {
    document.getElementById('ledColorPicker').style.display = e.target.checked ? 'flex' : 'none';
    saveSettings(true);
});
document.getElementById('globalLedColor').addEventListener('change', (e) => {
    saveSettings(true);
});
document.getElementById('ledEffect').addEventListener('change', (e) => {
    saveSettings(true);
});

document.getElementById('animMode').addEventListener('change', (e) => {
    saveSettings(true);
    playOledPreview(e.target.value);
});

document.getElementById('oledBrightness').addEventListener('change', (e) => {
    saveSettings(true);
});

document.getElementById('keyAnim').addEventListener('change', (e) => {
    saveSettings(true);
    let val = e.target.value;
    if (val == -1) val = document.getElementById('animMode').value;
    playOledPreview(val);
});

// ---- Debug log to file ---------------------------------------------------
async function refreshLogStatus() {
    try {
        const res = await fetch('/api/log?t=' + new Date().getTime());
        const st = await res.json();
        const cb = document.getElementById('appLogToFile');
        if (cb) cb.checked = !!st.enabled;
        if (!config.app) config.app = {};
        config.app.logToFile = !!st.enabled;
        const p = document.getElementById('log-path-text');
        if (p) {
            p.innerText = st.path
                ? st.path + (st.size ? ` (${(st.size / 1024).toFixed(0)} KB)` : '')
                : '';
        }
    } catch (e) {
        console.error('refreshLogStatus:', e);
    }
}

document.addEventListener('DOMContentLoaded', () => {
    const cb = document.getElementById('appLogToFile');
    if (cb) {
        cb.addEventListener('change', async () => {
            if (!config.app) config.app = {};
            config.app.logToFile = cb.checked;
            try {
                await fetch('/api/log', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ enabled: cb.checked })
                });
            } catch (e) {
                console.error('log toggle:', e);
            }
            refreshLogStatus();
        });
    }
    const openBtn = document.getElementById('btn-open-log');
    if (openBtn) {
        openBtn.addEventListener('click', async () => {
            try {
                const res = await fetch('/api/log/open', { method: 'POST' });
                const d = await res.json();
                if (!d.success) alert(d.error || 'Could not open the log folder');
            } catch (e) {
                console.error('open log folder:', e);
            }
        });
    }
    refreshLogStatus();
});

// SETTINGS MODAL
document.getElementById('btn-open-settings').addEventListener('click', () => {
    document.getElementById('settings-modal').style.display = 'flex';
    refreshLogStatus();
});
document.getElementById('btn-close-settings').addEventListener('click', () => {
    document.getElementById('settings-modal').style.display = 'none';
});
document.getElementById('btn-save-app-settings').addEventListener('click', () => {
    applyTheme(document.getElementById('appTheme').value);

    applyLanguage(document.getElementById('appLang').value);
    
    saveSettings(true);
    document.getElementById('settings-modal').style.display = 'none';
});

// ABOUT MODAL
const knob = document.getElementById('encoder-knob');
let isDraggingKnob = false;
let currentRotation = 0;
let startY = 0;

knob.addEventListener('mousedown', (e) => {
    isDraggingKnob = true;
    startY = e.clientY;
    knob.style.cursor = 'grabbing';
});
window.addEventListener('mouseup', () => {
    if(isDraggingKnob) {
        isDraggingKnob = false;
        knob.style.cursor = 'grab';
    }
});
window.addEventListener('mousemove', (e) => {
    if (!isDraggingKnob) return;
    const diff = startY - e.clientY;
    if (Math.abs(diff) > 5) {
        currentRotation += diff > 0 ? 15 : -15;
        knob.style.transform = `rotate(${currentRotation}deg)`;
        simulateAction(-3); // Simulate giro
        playOledVolume(diff > 0 ? 1 : -1);
        startY = e.clientY; // Reset for continuous rotation
    }
});

document.getElementById('btn-open-about').addEventListener('click', () => {
    document.getElementById('about-modal').style.display = 'flex';
});
document.getElementById('btn-close-about').addEventListener('click', () => {
    document.getElementById('about-modal').style.display = 'none';
});

document.querySelectorAll('.about-tab').forEach(tab => {
    tab.addEventListener('click', (e) => {
        document.querySelectorAll('.about-tab').forEach(t => {
            t.classList.remove('active');
            t.style.color = 'var(--text-muted)';
            t.style.borderBottomColor = 'transparent';
            t.style.fontWeight = 'normal';
        });
        e.target.classList.add('active');
        e.target.style.color = 'var(--primary)';
        e.target.style.borderBottomColor = 'var(--primary)';
        e.target.style.fontWeight = 'bold';
        
        document.querySelectorAll('.about-content').forEach(c => c.style.display = 'none');
        document.getElementById('about-content-' + e.target.getAttribute('data-tab')).style.display = 'block';
    });
});

document.getElementById('btn-check-updates').addEventListener('click', async () => {
    const btn = document.getElementById('btn-check-updates');
    const originalText = btn.innerText;
    btn.innerText = "...";
    btn.disabled = true;
    
    try {
        const res = await fetch('/api/force_update_check', { method: 'POST' });
        const data = await res.json();
        
        if (data.available) {
            // Show the banner that matches what the release actually contains:
            // the green one updates the app, the blue one flashes the ESP32.
            // (Before, this always showed the firmware banner, so an app-only
            // release ended in "No update available" when clicking it.)
            if (data.app_available) {
                document.getElementById('app-update-banner').style.display = 'block';
                document.getElementById('app-update-version').innerText = data.version;
            }
            if (data.firmware_available) {
                document.getElementById('update-banner').style.display = 'block';
                document.getElementById('update-version').innerText = data.version;
            }
            alert("New version available!");
        } else {
            alert("You are on the latest version.");
        }
    } catch(e) {
        alert("Connection error");
    }
    
    btn.innerText = originalText;
    btn.disabled = false;
});

setInterval(async () => {
    try {
        const res = await fetch('/api/status?t=' + new Date().getTime());
        const data = await res.json();
        
        // WiFi Status
        fetch('/api/get_wifi_status').then(r => r.json()).then(wifi => {
            const wifiSpan = document.getElementById('wifiStatusText');
            if(wifiSpan) {
                if(wifi.connected) {
                    wifiSpan.innerText = `Connected to ${wifi.ssid} (${wifi.ip})`;
                    wifiSpan.style.color = '#4ade80';
                } else {
                    wifiSpan.innerText = `Disconnected`;
                    wifiSpan.style.color = 'var(--text-muted)';
                }
            }
        }).catch(e => {});
        
        const dot = document.getElementById('status-dot');
        const text = document.getElementById('status-text');
        const pingText = document.getElementById('ping-text');
        const lang = document.getElementById('appLang').value || 'en';
        
        if (data.connected) {
            dot.style.background = '#22c55e';
            dot.style.boxShadow = '0 0 8px #22c55e';
            let ctext = i18n[lang].device_connected;
            
            let iconHtml = '';
            let batHtml = '';
            if (data.type === 'USB') {
                iconHtml = '<svg style="margin-left:5px; vertical-align:middle;" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M10 2v7.31"/><path d="M14 9.3V1.99"/><path d="M10 15v4.5a2.5 2.5 0 0 0 5 0V15"/><rect x="8" y="9" width="8" height="6" rx="1"/></svg>';
            } else if (data.type === 'Bluetooth') {
                iconHtml = '<svg style="margin-left:5px; vertical-align:middle;" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m6.5 6.5 11 11L12 23V1l5.5 5.5-11 11"/></svg>';
                if (data.battery !== null && data.battery !== undefined) {
                    batHtml = `<span style="font-size:12px; color:#aaa; margin-left:8px; vertical-align:middle;">🔋 ${data.battery}%</span>`;
                }
            }
            text.innerHTML = ctext + iconHtml + batHtml;
            
            if (pingText) {
                pingText.style.display = 'inline';
                pingText.innerText = `(${data.ping}ms)`;
            }
        } else {
            dot.style.background = '#ef4444';
            dot.style.boxShadow = '0 0 8px #ef4444';
            text.innerText = i18n[lang].device_disconnected;
            if (pingText) pingText.style.display = 'none';
        }
    } catch(e) {}
}, 2000);

fetchConfig();

// OTA Updater logic (firmware)
setInterval(async () => {
    try {
        const res = await fetch('/api/update_check');
        const data = await res.json();
        if (data.available) {
            document.getElementById('update-banner').style.display = 'block';
            document.getElementById('update-version').innerText = data.version;
        }
    } catch(e) {}
}, 60000); // Check UI every 60s

async function startUpdate() {
    const msg = "Are you sure you want to update? Device will restart.";
    if(!confirm(msg)) return;

    const banner = document.getElementById('update-banner');
    banner.innerHTML = "Updating... DO NOT DISCONNECT. Check device screen.";

    try {
        const res = await fetch('/api/do_update', { method: 'POST' });
        const data = await res.json();
        if (data.success) {
            alert("Update successful!");
            banner.style.display = 'none';
        } else {
            alert("Error: " + data.error);
            banner.style.display = 'none';
        }
    } catch(e) {
        alert("Network error.");
    }
}

// OTA Updater logic (the BindDeck app itself)
setInterval(async () => {
    try {
        const res = await fetch('/api/app_update_check');
        const data = await res.json();
        if (data.available) {
            document.getElementById('app-update-banner').style.display = 'block';
            document.getElementById('app-update-version').innerText = data.version;
        }
    } catch(e) {}
}, 60000); // Check UI every 60s

async function startAppUpdate() {
    const msg = "Update BindDeck now? The app will close and reopen automatically on the new version.";
    if (!confirm(msg)) return;

    const banner = document.getElementById('app-update-banner');
    const btn = document.getElementById('btn-app-update');
    if (btn) { btn.disabled = true; }
    banner.innerHTML = "Downloading update... the app will restart itself in a moment.";

    try {
        const res = await fetch('/api/do_app_update', { method: 'POST' });
        const data = await res.json();
        if (!data.success) {
            alert("Error: " + data.error);
            banner.style.display = 'none';
        }
        // On success there is nothing else to do here: the backend downloads
        // the new .exe, schedules the swap+relaunch and then exits this process.
    } catch(e) {
        // A network error here is expected once the app closes itself mid-request.
    }
}

// CLOSE MODAL LOGIC
window.showCloseModal = function() {
    document.getElementById('close-modal').style.display = 'flex';
};

document.getElementById('btn-close-cancel').addEventListener('click', () => {
    document.getElementById('close-modal').style.display = 'none';
});

document.getElementById('btn-close-minimize').addEventListener('click', async () => {
    document.getElementById('close-modal').style.display = 'none';
    if (document.getElementById('closeRemember').checked) {
        document.getElementById('closeMode').value = 'minimize';
        await saveSettings(true);
    }
    fetch('/api/window/minimize', { method: 'POST' });
});

document.getElementById('btn-close-quit').addEventListener('click', async () => {
    document.getElementById('close-modal').style.display = 'none';
    if (document.getElementById('closeRemember').checked) {
        document.getElementById('closeMode').value = 'quit';
        await saveSettings(true);
    }
    fetch('/api/window/quit', { method: 'POST' });
});

function flashFirmware() {
    const btn = document.getElementById('btn-flash-firmware');
    const originalText = btn.innerHTML;
    btn.innerHTML = '<span data-i18n="flashing">Installing...</span>';
    btn.disabled = true;
    
    fetch('/api/flash', {method: 'POST'})
    .then(res => res.json())
    .then(data => {
        if(data.success) {
            alert("Firmware installed successfully!");
        } else {
            alert("Error installing firmware: " + data.error);
        }
    })
    .catch(e => {
        alert("Connection error: " + e);
    })
    .finally(() => {
        btn.innerHTML = originalText;
        btn.disabled = false;
    });
}


// GUIDED TOUR (SPOTLIGHT) LOGIC
// Each step optionally targets a real UI element (`selector`) so the tour highlights
// it in place instead of showing a generic wall of text. `selector: null` centers
// the card on screen with a full dim background (used for the intro/outro steps).
const tourSteps = {
    en: [
        {
            selector: null,
            title: "Welcome to BindDeck!",
            text: "Let's give you a guided tour of the app. We'll walk through it step by step so you know exactly where everything is."
        },
        {
            selector: "#btn-flash-bundled",
            placement: "right",
            title: "1. Install the firmware",
            text: "First things first: connect your ESP32 via USB and click here to flash the official firmware onto it. This is the only required step before anything else works."
        },
        {
            selector: ".left-panel",
            placement: "right",
            title: "2. Device Settings",
            text: "Here you connect your ESP32 (USB, Bluetooth or Wi-Fi) and tweak global behavior: OLED animation, brightness, the encoder action and LEDs."
        },
        {
            selector: ".device-mockup",
            placement: "top",
            title: "3. Pick a key to configure",
            text: "This mockup mirrors your physical device. Click any switch (SW1-SW8) or the encoder to select it and configure what it does."
        },
        {
            selector: "#config-panel",
            placement: "left",
            title: "4. Assign an action",
            text: "Once a key is selected, this panel lights up. Choose whether it opens an app, sends a shortcut or types text, and optionally set a custom on-screen text."
        },
        {
            selector: "#btn-sync-header",
            placement: "bottom",
            title: "5. Don't forget to Sync",
            text: "After changing anything, press this button to push the configuration to your ESP32. Without syncing, your device keeps the old settings."
        },
        {
            selector: ".test-mode-toggle",
            placement: "bottom",
            title: "6. Try it without hardware",
            text: "Turn on Test Mode to click the virtual buttons and drag the virtual encoder, simulating your device even if it's not connected yet."
        },
        {
            selector: ".social-links",
            placement: "top",
            title: "Thank you for using BindDeck!",
            text: "We really appreciate you trying the app. You can always reopen this tour from the (?) icon in the header. If you'd like to support the project, these icons are the place to do it."
        }
    ],
    es: [
        {
            selector: null,
            title: "¡Bienvenido a BindDeck!",
            text: "Vamos a hacer un tour guiado por la app, paso a paso, para que sepas exactamente dónde está cada cosa."
        },
        {
            selector: "#btn-flash-bundled",
            placement: "right",
            title: "1. Instala el firmware",
            text: "Lo primero: conecta tu ESP32 por USB y pulsa aquí para flashear el firmware oficial. Es el único paso imprescindible antes de que todo lo demás funcione."
        },
        {
            selector: ".left-panel",
            placement: "right",
            title: "2. Ajustes del dispositivo",
            text: "Aquí conectas tu ESP32 (USB, Bluetooth o Wi-Fi) y ajustas el comportamiento global: animación OLED, brillo, acción del encoder y LEDs."
        },
        {
            selector: ".device-mockup",
            placement: "top",
            title: "3. Elige una tecla para configurar",
            text: "Esta maqueta representa tu dispositivo físico. Haz clic en cualquier switch (SW1-SW8) o en el encoder para seleccionarlo y configurar qué hace."
        },
        {
            selector: "#config-panel",
            placement: "left",
            title: "4. Asigna una acción",
            text: "Al seleccionar una tecla, este panel se activa. Elige si abre una app, envía un atajo o escribe texto, y opcionalmente define un texto personalizado en pantalla."
        },
        {
            selector: "#btn-sync-header",
            placement: "bottom",
            title: "5. No olvides Sincronizar",
            text: "Tras cualquier cambio, pulsa este botón para enviar la configuración a tu ESP32. Si no sincronizas, el dispositivo mantiene los ajustes anteriores."
        },
        {
            selector: ".test-mode-toggle",
            placement: "bottom",
            title: "6. Pruébalo sin hardware",
            text: "Activa el Modo Prueba para pulsar los botones virtuales y arrastrar el encoder virtual, simulando tu dispositivo aunque aún no esté conectado."
        },
        {
            selector: ".social-links",
            placement: "top",
            title: "¡Gracias por usar BindDeck!",
            text: "Agradecemos mucho que pruebes la app. Puedes reabrir este tour desde el icono (?) de la cabecera. Si quieres apoyar el proyecto, estos iconos son el lugar para hacerlo."
        }
    ]
};

let currentTutorialStep = 0;
let tourResizeHandler = null;

function getTourLang() {
    const el = document.getElementById('appLang');
    return (el && el.value) || (config.app && config.app.lang) || 'en';
}

function getTourSteps() {
    return tourSteps[getTourLang()] || tourSteps.en;
}

function positionTourCard(step) {
    const steps = getTourSteps();
    const data = steps[step];
    const overlay = document.getElementById('tutorial-modal');
    const highlight = document.getElementById('tour-highlight');
    const card = document.getElementById('tour-card');
    const target = data.selector ? document.querySelector(data.selector) : null;

    if (!target) {
        highlight.style.display = 'none';
        overlay.classList.add('tour-dim-full');
        card.style.top = '50%';
        card.style.left = '50%';
        card.style.transform = 'translate(-50%, -50%)';
        return;
    }

    overlay.classList.remove('tour-dim-full');
    card.style.transform = 'none';

    const rect = target.getBoundingClientRect();
    const pad = 8;
    highlight.style.display = 'block';
    highlight.style.top = (rect.top - pad) + 'px';
    highlight.style.left = (rect.left - pad) + 'px';
    highlight.style.width = (rect.width + pad * 2) + 'px';
    highlight.style.height = (rect.height + pad * 2) + 'px';

    const margin = 18;
    const cardW = card.offsetWidth || 320;
    const cardH = card.offsetHeight || 200;
    let top, left;

    switch (data.placement) {
        case 'right':
            left = rect.right + margin;
            top = rect.top;
            break;
        case 'left':
            left = rect.left - margin - cardW;
            top = rect.top;
            break;
        case 'top':
            left = rect.left;
            top = rect.top - margin - cardH;
            break;
        case 'bottom':
        default:
            left = rect.right - cardW;
            top = rect.bottom + margin;
            break;
    }

    const vw = window.innerWidth, vh = window.innerHeight;
    left = Math.max(12, Math.min(left, vw - cardW - 12));
    top = Math.max(12, Math.min(top, vh - cardH - 12));

    card.style.left = left + 'px';
    card.style.top = top + 'px';
}

function showTutorialStep(step) {
    const steps = getTourSteps();
    if (step < 0 || step >= steps.length) return;

    const overlay = document.getElementById('tutorial-modal');
    overlay.style.display = 'block';
    document.getElementById('tour-step-badge').innerText = step + 1;
    document.getElementById('tut-title').innerText = steps[step].title;
    document.getElementById('tut-text').innerHTML = steps[step].text;
    document.getElementById('tut-progress').innerText = (step + 1) + " / " + steps.length;

    document.getElementById('tut-btn-back').style.display = step === 0 ? 'none' : 'inline-block';
    document.getElementById('tut-btn-next').innerText = (step === steps.length - 1)
        ? (getTourLang() === 'es' ? 'Finalizar' : 'Finish')
        : (getTourLang() === 'es' ? 'Siguiente' : 'Next');

    const dots = document.getElementById('tour-dots');
    dots.innerHTML = '';
    steps.forEach((_, i) => {
        const dot = document.createElement('span');
        if (i === step) dot.className = 'active';
        dots.appendChild(dot);
    });

    // Wait a frame so the card has rendered at its final size before measuring it.
    requestAnimationFrame(() => positionTourCard(step));

    if (!tourResizeHandler) {
        tourResizeHandler = () => positionTourCard(currentTutorialStep);
        window.addEventListener('resize', tourResizeHandler);
        window.addEventListener('scroll', tourResizeHandler, true);
    }
}

function nextTutorialStep() {
    currentTutorialStep++;
    if (currentTutorialStep >= getTourSteps().length) {
        closeTutorial();
    } else {
        showTutorialStep(currentTutorialStep);
    }
}

function prevTutorialStep() {
    if (currentTutorialStep > 0) {
        currentTutorialStep--;
        showTutorialStep(currentTutorialStep);
    }
}

function closeTutorial() {
    document.getElementById('tutorial-modal').style.display = 'none';
    if (tourResizeHandler) {
        window.removeEventListener('resize', tourResizeHandler);
        window.removeEventListener('scroll', tourResizeHandler, true);
        tourResizeHandler = null;
    }
    if (!config.app) config.app = {};
    config.app.tutorialSeen = true;
    try {
        fetch('/api/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(config)
        });
    } catch(e) {}
}

// Auto-show tutorial on first run
window.addEventListener('DOMContentLoaded', () => {
    document.getElementById('tut-btn-next').addEventListener('click', nextTutorialStep);
    document.getElementById('tut-btn-back').addEventListener('click', prevTutorialStep);
    document.getElementById('tut-btn-skip').addEventListener('click', closeTutorial);

    document.getElementById('btn-tutorial-header').addEventListener('click', () => {
        currentTutorialStep = 0;
        showTutorialStep(0);
    });
});

function saveWifiConfig() {
    const ssid = document.getElementById('wifiSSID').value;
    const pwd = document.getElementById('wifiPass').value;
    if (!ssid) return;
    
    fetch('/api/send_config', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({cmd: `CFG:WIFI:${ssid}|${pwd}\n`})
    }).then(res => {
        if(res.ok) alert("Wi-Fi configuration sent to the device. The Wi-Fi connection will restart.");
    });
}

function toggleCustomAnim() {
    const animMode = document.getElementById('animMode').value;
    const container = document.getElementById('customAnimContainer');
    if(animMode == "4") {
        container.style.display = 'block';
    } else {
        container.style.display = 'none';
    }
}

function uploadCustomAnim() {
    const fileInput = document.getElementById('customAnimFile');
    const status = document.getElementById('customAnimStatus');
    
    if (fileInput.files.length === 0) return;
    
    const file = fileInput.files[0];
    status.innerText = "Uploading " + file.name + "...";
    status.style.color = "var(--text-main)";
    
    const formData = new FormData();
    formData.append('file', file);
    
    fetch('/api/upload_anim', {
        method: 'POST',
        body: formData
    })
    .then(res => res.json())
    .then(data => {
        if(data.success) {
            status.innerText = "Animation saved!";
            status.style.color = "var(--primary)";
        } else {
            status.innerText = "Error: " + data.error;
            status.style.color = "red";
        }
    })
    .catch(err => {
        status.innerText = "Connection error.";
        status.style.color = "red";
    });
}





document.getElementById('encMode').addEventListener('change', (e) => {
    const val = e.target.value;
    if (document.getElementById('encAppContainer')) document.getElementById('encAppContainer').style.display = (val == 5) ? 'block' : 'none';
});


function buildAcList(inputEl, listEl, type) {
    inputEl.addEventListener('focus', () => updateAcList(inputEl, listEl, type));
    inputEl.addEventListener('click', () => updateAcList(inputEl, listEl, type));
    inputEl.addEventListener('input', () => updateAcList(inputEl, listEl, type));

    document.addEventListener('click', (e) => {
        if (!inputEl.contains(e.target) && !listEl.contains(e.target)) listEl.style.display = 'none';
    });
    window.addEventListener('scroll', (e) => {
        if (e.target === listEl || listEl.contains(e.target)) return;
        if (listEl.style.display === 'block') {
            const rect = inputEl.getBoundingClientRect();
            listEl.style.top = rect.bottom + 'px';
            listEl.style.left = rect.left + 'px';
            // Hide if it goes off screen
            if (rect.bottom < 0 || rect.top > window.innerHeight || rect.width === 0) {
                listEl.style.display = 'none';
            }
        }
    }, true);

}
async function updateAcList(inputEl, listEl, type) {
    if (type === 'action' && document.getElementById('actionType').value !== 'app') {
        listEl.style.display = 'none';
        return;
    }
    
    let sourceApps = installedApps;
    if (type === 'enc') {
        try {
            const res = await fetch('/api/audio_apps');
            sourceApps = await res.json();
        } catch (e) {
            sourceApps = [];
        }
    }
    
    if (!sourceApps.length) {
        listEl.style.display = 'none';
        return;
    }
    
    const q = inputEl.value.toLowerCase();
    const filtered = sourceApps.filter(a => a.name.toLowerCase().includes(q) || a.exe.toLowerCase().includes(q));
    listEl.innerHTML = '';
    if (filtered.length === 0) { listEl.style.display = 'none'; return; }
    
    filtered.forEach(a => {
        const item = document.createElement('div');
        item.className = 'ac-item';
        
        const img = document.createElement('img');
        img.src = a.icon || 'data:image/svg+xml;utf8,<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24"><rect width="24" height="24" fill="%23444"/></svg>';
        
        const textDiv = document.createElement('div');
        textDiv.className = 'ac-text';
        const nameDiv = document.createElement('div'); nameDiv.className = 'ac-name'; nameDiv.innerText = a.name;
        const pathDiv = document.createElement('div'); pathDiv.className = 'ac-path'; pathDiv.innerText = type === 'enc' ? a.exe : a.path;
        
        textDiv.appendChild(nameDiv); textDiv.appendChild(pathDiv);
        item.appendChild(img); item.appendChild(textDiv);
        
        item.addEventListener('click', () => {
            inputEl.value = type === 'enc' ? a.exe : a.path;
            listEl.style.display = 'none';
            // trigger save
            if (type === 'enc') {
                config.esp32.encApp = a.exe;
                saveSettings();
            } else {
                config.keys[currentKey].value = a.path;
                saveSettings();
            }
        });
        listEl.appendChild(item);
    });
        listEl.style.display = 'block';
    const rect = inputEl.getBoundingClientRect();
    listEl.style.position = 'fixed';
    listEl.style.top = rect.bottom + 'px';
    listEl.style.left = rect.left + 'px';
    listEl.style.width = rect.width + 'px';

}

setTimeout(() => {
    const encIn = document.getElementById('encApp');
    const encLst = document.getElementById('encAppAcList');
    if (encIn && encLst) buildAcList(encIn, encLst, 'enc');
    
    const actIn = document.getElementById('actionValue');
    const actLst = document.getElementById('valueAcList');
    if (actIn && actLst) buildAcList(actIn, actLst, 'action');
}, 1000);

let brtTimeout;
document.getElementById('oledBrightness').addEventListener('input', (e) => {
    const valSpan = document.getElementById('brightness-val');
    if (valSpan) valSpan.innerText = e.target.value + '%';
    clearTimeout(brtTimeout);
    brtTimeout = setTimeout(() => {
        saveSettings(true);
    }, 200); // Debounce real-time update
});

// Flash bundled firmware
const btnFlashBundled = document.getElementById('btn-flash-bundled');
if (btnFlashBundled) {
    btnFlashBundled.addEventListener('click', async () => {
        const lang = document.getElementById('appLang').value || 'en';
        if(!confirm('Are you sure you want to install the Official Firmware? Device will be overwritten.')) return;
        
        const originalText = btnFlashBundled.innerText;
        btnFlashBundled.innerText = 'Installing...';
        btnFlashBundled.disabled = true;
        
        try {
            const res = await fetch('/api/flash_bundled', { method: 'POST' });
            const data = await res.json();
            if (data.success) {
                alert('Firmware installed successfully! The device is restarting.');
            } else {
                alert('Error: ' + data.error);
            }
        } catch(err) {
            alert('Connection error');
        }
        
        btnFlashBundled.innerText = originalText;
        btnFlashBundled.disabled = false;
    });
}
