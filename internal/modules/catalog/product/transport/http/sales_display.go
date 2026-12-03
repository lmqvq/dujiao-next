package producthttp

import (
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/dujiao-next/internal/shared/jsonmap"
)

// lldcard 定制：前台展示销量。
//
// 数据源是 settings 表 key=product_sales_display，值为 {"1": 5620, "6": 3480}，
// 存储类型必须是 BLOB（jsonmap.JSON 的 Scan 只接受 []byte），由部署目录下的
// sales_boost.py 每日维护，后端只读。
//
// 设计约束：不改 products/order/payment 任何表结构，也不参与库存与下单计算，
// 仅作为展示字段附加到公开商品 DTO 上。
//
// 缓存 60 秒，避免每个公开商品请求都查库。

const (
	salesDisplaySettingKey = "product_sales_display"
	salesDisplayCacheTTL   = 60 * time.Second
)

// SettingsReader 是展示销量所需的最小设置读取端口。
type SettingsReader interface {
	GetByKey(key string) (jsonmap.JSON, error)
}

var (
	salesDisplayMu     sync.RWMutex
	salesDisplayMap    map[uint]int64
	salesDisplayExpire time.Time
	salesDisplayReader SettingsReader
)

// BindSalesDisplay 注册设置读取器；构建 HTTP 路由时调用一次即可，可重复调用。
func BindSalesDisplay(reader SettingsReader) {
	salesDisplayMu.Lock()
	salesDisplayReader = reader
	salesDisplayMap = nil
	salesDisplayExpire = time.Time{}
	salesDisplayMu.Unlock()
}

// SalesDisplayFor 返回商品的展示销量；未配置或读取失败时返回 0。
func SalesDisplayFor(productID uint) int64 {
	if productID == 0 {
		return 0
	}

	salesDisplayMu.RLock()
	if salesDisplayMap != nil && time.Now().Before(salesDisplayExpire) {
		value := salesDisplayMap[productID]
		salesDisplayMu.RUnlock()
		return value
	}
	salesDisplayMu.RUnlock()

	return reloadSalesDisplay()[productID]
}

func reloadSalesDisplay() map[uint]int64 {
	salesDisplayMu.Lock()
	defer salesDisplayMu.Unlock()

	if salesDisplayMap != nil && time.Now().Before(salesDisplayExpire) {
		return salesDisplayMap
	}

	var raw jsonmap.JSON
	if salesDisplayReader != nil {
		if value, err := salesDisplayReader.GetByKey(salesDisplaySettingKey); err == nil {
			raw = value
		}
	}

	salesDisplayMap = parseSalesDisplay(raw)
	salesDisplayExpire = time.Now().Add(salesDisplayCacheTTL)
	return salesDisplayMap
}

func parseSalesDisplay(raw jsonmap.JSON) map[uint]int64 {
	result := make(map[uint]int64, len(raw))
	for key, value := range raw {
		id, err := strconv.ParseUint(strings.TrimSpace(key), 10, 64)
		if err != nil || id == 0 {
			continue
		}
		if n, ok := toInt64(value); ok && n > 0 {
			result[uint(id)] = n
		}
	}
	return result
}

func toInt64(value interface{}) (int64, bool) {
	switch typed := value.(type) {
	case float64:
		return int64(typed), true
	case float32:
		return int64(typed), true
	case int:
		return int64(typed), true
	case int64:
		return typed, true
	case string:
		n, err := strconv.ParseInt(strings.TrimSpace(typed), 10, 64)
		return n, err == nil
	case interface{ Int64() (int64, error) }:
		n, err := typed.Int64()
		return n, err == nil
	}
	return 0, false
}
