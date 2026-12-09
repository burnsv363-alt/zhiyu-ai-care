# 安卓壳：用 Android Studio 打开就能跑（apps/mobile-shell）

护理员端本来就是网页（/m/staff）。要装到安卓手机上，用 Capacitor 包一层 WebView 最省事：
壳里不放前端产物，直接加载正在跑的网页 —— 演示当天改了界面也不用重新装 APK。

## 一、现在有什么

    apps/mobile-shell/
      capacitor.config.ts        appId com.zhiyu.care / 应用名「智语照护」/ 加载地址在这里改
      www/index.html             占位页（只为满足 Capacitor 的 webDir 校验）
      android/                   Capacitor 7 生成的 Gradle 工程，用 Android Studio 打开这个目录
        app/src/main/AndroidManifest.xml   已开 usesCleartextTraffic + RECORD_AUDIO
        app/src/main/res/values/strings.xml  app_name = 智语照护

Capacitor 版本：cli / core / android 均 7.6.10；compileSdk 35、minSdk 23、JDK 21。

## 二、本机现状（2026-11-26 实测）

| 项 | 状态 |
| --- | --- |
| JDK 21 | 有，C:\Program Files\Java\jdk-21.0.11（JAVA_HOME 已设） |
| Android Studio | 没装 |
| Android SDK / adb / gradle | 都没有（ANDROID_HOME 未设，adb 不在 PATH） |

所以：**工程已经就位，但本机还没打出 APK**。装上 Android Studio（它自带 SDK、adb、Gradle 支持）后按第三节走，
第一次打开会提示下载 SDK Platform 35，点同意即可。

## 三、三步跑起来

1) 起服务（另开一个终端，别关）

    pnpm dev

   网页 http://127.0.0.1:3000/m/staff 能打开，就说明 API 与前端都通了。

2) 把壳指向这台电脑（真机必须同一 Wi-Fi）

   真机：http://<电脑局域网IP>:3000/m/staff
   模拟器（AVD）：http://10.0.2.2:3000/m/staff     ← AVD 里 10.0.2.2 才是宿主机
   取 IP：powershell -NoProfile -ExecutionPolicy Bypass -File scripts/phone-ready.ps1 会打印局域网 IPv4；或 ipconfig 看 WLAN 的 IPv4

   改地址有两种方式，任选一种：

    - 直接改 apps/mobile-shell/capacitor.config.ts 里的 url
    - 或临时用环境变量：ZHIYU_APP_URL=http://192.168.1.20:3000/m/staff pnpm android:sync

   然后

    pnpm android:sync     # 把地址与 www 写进 android 工程
    pnpm android:open     # Android Studio 打开 apps/mobile-shell/android

3) 在 Android Studio 里点绿色 ▶ Run（选真机或 AVD）

   命令行等价：pnpm android:run

## 四、壳的行为，别踩这几个坑

- 壳加载的是**实时网页**：前端改动刷新即生效，不用重装 APK。
- 断网/服务没起 = 白屏。这台机器上白屏先查两件事：3000 是否在跑、地址里的 IP 是否还是当前 IP（换 Wi-Fi 会变）。
- 第一次点「按住说话」会弹麦克风权限，选允许；点过拒绝要去 设置 → 应用 → 智语照护 → 权限 里手动开。
- http 必须开 cleartext（已开）。若换成 https 影子端口 3001，自签证书会被 WebView 拦，不建议现场用。

## 五、没有 Android Studio 也能用（PWA）

手机浏览器打开 http://<电脑IP>:3000/m/staff → 浏览器菜单「添加到主屏幕」，
图标、全屏、麦克风都能用，和装 App 体验接近。演示现场网络不稳时这条路更保险。

## 六、卡点速查

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 白屏 | 地址不通（IP 变了 / 服务没起 / 手机不在同一网段） | 手机浏览器直接开同一 URL 验证；跨网段必失败 |
| 报 net::ERR_CLEARTEXT_NOT_PERMITTED | Manifest 没开 cleartext | 确认 usesCleartextTraffic="true" 后重新 sync + Run |
| 点麦克风没反应 | 权限被拒 / manifest 缺 RECORD_AUDIO | 设置里开权限；确认 Manifest 有该权限 |
| Gradle 下载卡住 | 默认源慢 | 在 android/gradle.properties 用阿里云镜像，或让 Android Studio 挂代理 |
| 提示 SDK 未安装 | 首次打开没下 SDK 35 | SDK Manager 里装 Android 15 (API 35) + Build-Tools |
| 装不上 APK（真机） | 未知来源被禁 | 手机设置里允许该来源安装 |

## 七、要出正式包

1. 先定好 appId（现在 com.zhiyu.care，上架后不能改）。
2. 生成 keystore：Android Studio → Build → Generate Signed Bundle / APK → Create new…，keystore 与口令妥善保存（丢了不能升级）。
3. 在 android/app/build.gradle 里配 signingConfigs release，再生成 AAB/APK。
4. 上架需要隐私政策链接：本项目 /privacy 页可直接作为政策页引用。

## 八、顺带：系统知识库演示素材

管理台 → 知识库 → 系统知识库 → 上传 `docs/系统知识库示例.md`（分类选「制度流程」），
上传后到「待审核」里确认，管理员再问「我们机构探视时间是几点」就能答出制度原文。
