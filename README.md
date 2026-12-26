# Heying TV Live Config

合映 TV 的直播远程配置，Android TV APK 运行时会自动读取，不需要重新安装 APK。

- jsDelivr：`https://cdn.jsdelivr.net/gh/gzdudu2025/heying-live-config@main/config.json`
- GitHub raw：`https://raw.githubusercontent.com/gzdudu2025/heying-live-config/main/config.json`

## 自动更新

- `scripts/update_sources.py` 会读取 iptv-org 的公开频道列表，按频道名匹配 CCTV / 地方卫视，验证候选 HLS 地址是否可访问，最多为每个频道写入 4 条备用线路到 `fallbacks`。
- `.github/workflows/update.yml` 每 6 小时自动运行一次（也可以手动 Run workflow），只有验证后的 `fallbacks` 发生变化才提交 `config.json`。
- 盒子端启动和定时都会拉取该配置；拉取成功后立刻用于后续频道解析和健康检测，并缓存最后一次可用配置，源站短暂不可用时不会丢失备用线路。

## 配置格式

```json
{
  "version": 123,
  "healthIntervalMinutes": 5,
  "channels": [],
  "fallbacks": {
    "zb-cctv1": ["https://example.com/cctv1.m3u8"]
  }
}
```

- `fallbacks`：按盒子内频道 id（如 `zb-cctv1`、`zb-zjws`）放最多 4 条备用 HLS 地址。
- `channels`：可选，用于覆盖频道名、设置 `altIds` 或切换 `provider`（`zjdr` / `gzstv`），格式与盒子内 `applyLiveConfig` 一致。

这个仓库只放公开直播地址，不含任何账号、密码或 APK 私密数据。
