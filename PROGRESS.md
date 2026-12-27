# Met Wallpaper 项目进度

**已完成 14 / 15 项**　·　进行中 1 项

[测试分支](https://github.com/Coalllball/metwall/tree/ux/auto-layout-qa) · [Actions 运行日志](https://github.com/Coalllball/metwall/actions/runs/52088208639) · [![CI](https://github.com/Coalllball/metwall/actions/workflows/ci.yml/badge.svg?branch=ux%2Fauto-layout-qa)](https://github.com/Coalllball/metwall/actions/workflows/ci.yml?query=branch%3Aux%2Fauto-layout-qa)

| 编号 | 状态 | 工作 | 验收与结果 |
| --- | --- | --- | --- |
| 1 | ✅ 完成 | 面板与离线浏览 | 19 件种子作品、4 件精选、网格与瀑布流、画幅筛选、收藏和历史。Chrome 通过 320–1920 px 共 17 种宽度检查。 |
| 2 | ✅ 完成 | 搜索、缓存与数据保护 | 搜索先显示本地结果，验证断网回退、取消旧请求、原子写入和旧收藏恢复。 |
| 3 | ✅ 完成 | 原作与九种壁纸预览 | 浏览器已逐一切换九种风格，模拟应用后核对历史。预览不写入历史。 |
| 4 | ✅ 完成 | 安装包与静态文件 | Windows 独立 wheel 安装已验证静态文件、字体和 19 组作品资源。 |
| 5 | ✅ 完成 | CLI 历史与定时轮换 | 成功后记录具体风格。已模拟验证三平台参数、冻结路径及 Linux 读取失败保护。 |
| 6 | ✅ 完成 | 横竖画幅自动排版 | 自动模式按实际图像和屏幕逐屏选择。已验证 85% 裁剪阈值、横竖双屏、手选与随机模式。 |
| 7 | ✅ 完成 | 面板自动预览与手动覆盖 | Chrome 已验证自动识别为展签、九种手选风格、随机与历史回看。桌面设置调用用模拟对象验证。 |
| 8 | ✅ 完成 | macOS 适配 | 已实现主屏旋转和 Retina、AppKit 与 System Events 路径回读、LaunchAgent 更新与回滚。17 项模拟测试通过。 |
| 9 | ✅ 完成 | Linux 适配 | 已实现 X11 与 Wayland 尺寸检测、GNOME 双键、KDE 和 feh 分流，桌面与排程模拟测试通过。托管验证见第 13 项。 |
| 10 | ✅ 完成 | 托管环境验证配置 | 已配置独立 Ubuntu Xvfb 横竖屏回读，以及 macOS 主屏设置与路径验证。 |
| 11 | ✅ 完成 | 整体验收与文档 | 旧版和新版依赖各通过 154 项测试。已复测浏览器流程、更新中英文文档和截图。 |
| 12 | ✅ 完成 | 独立测试分支 | 已推送 ux/auto-layout-qa（dbbc3ad），保留 main 和 v0.1.0 不变。 |
| 13 | ✅ 完成 | Linux 托管验证 | Ubuntu 24.04（Python 3.9）和 26.04（3.12）通过，Xvfb 横竖屏 feh 设置后已通过像素比对。 |
| 14 | 🟡 进行中 | macOS 托管验证 | 首次识别 1024×768，系统命令成功但壁纸仍为 Black.png。已增加 AppKit 支持，等待路径与当前桌面一致才报告成功，正在复测。 |
| 15 | ✅ 完成 | Windows 托管验证 | Windows 托管环境安装、测试、平台体检和出图全部通过。 |

## 验收清单

- [x] 1. 面板与离线浏览
- [x] 2. 搜索、缓存与数据保护
- [x] 3. 原作与九种壁纸预览
- [x] 4. 安装包与静态文件
- [x] 5. CLI 历史与定时轮换
- [x] 6. 横竖画幅自动排版
- [x] 7. 面板自动预览与手动覆盖
- [x] 8. macOS 适配
- [x] 9. Linux 适配
- [x] 10. 托管环境验证配置
- [x] 11. 整体验收与文档
- [x] 12. 独立测试分支
- [x] 13. Linux 托管验证
- [ ] 14. macOS 托管验证
- [x] 15. Windows 托管验证
