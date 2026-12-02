package cardsecrethttp

import (
	"bytes"
	"errors"
	"strconv"
	"strings"
	"time"

	"github.com/dujiao-next/internal/constants"
	auditlogapp "github.com/dujiao-next/internal/modules/auditlog/application"
	cardsecretapp "github.com/dujiao-next/internal/modules/cardsecret/application"
	cardsecretdomain "github.com/dujiao-next/internal/modules/cardsecret/domain"
	"github.com/dujiao-next/internal/platform/http/ginutil"
	"github.com/dujiao-next/internal/platform/http/response"
	"github.com/dujiao-next/internal/shared/jsonmap"

	"github.com/gin-gonic/gin"
)

type Service interface {
	CreateCardSecretBatch(cardsecretapp.CreateCardSecretBatchInput) (*cardsecretdomain.Batch, int, error)
	ImportCardSecretCSV(cardsecretapp.ImportCardSecretCSVInput) (*cardsecretdomain.Batch, int, error)
	ListCardSecrets(cardsecretapp.ListCardSecretInput) ([]cardsecretdomain.Secret, int64, error)
	UpdateCardSecret(id uint, secret, status string) (*cardsecretdomain.Secret, error)
	BatchUpdateCardSecretStatus(ids []uint, batchID uint, filter cardsecretapp.ListCardSecretInput, status string) (int64, error)
	BatchDeleteCardSecrets(ids []uint, batchID uint, filter cardsecretapp.ListCardSecretInput) (int64, error)
	ExportCardSecrets(ids []uint, batchID uint, filter cardsecretapp.ListCardSecretInput, format string) ([]byte, string, error)
	ExportAvailableCardSecrets(cardsecretapp.ExportAvailableCardSecretInput) (*cardsecretapp.ExportAvailableCardSecretResult, error)
	GetStats(productID, skuID uint) (*cardsecretapp.CardSecretStats, error)
	ListBatches(productID, skuID uint, page, pageSize int) ([]cardsecretapp.CardSecretBatchSummary, int64, error)
}

// AuditRecorder 记录卡密敏感操作，用于事后追查导出/出库行为。
// 允许为 nil：审计不可用时不阻塞业务。
type AuditRecorder interface {
	Record(input auditlogapp.AuthzRecord) error
}

type AdminHandler struct {
	service Service
	audit   AuditRecorder
}

func NewAdminHandler(service Service, audit AuditRecorder) *AdminHandler {
	if service == nil {
		panic("card secret admin handler: required dependency is nil")
	}
	return &AdminHandler{service: service, audit: audit}
}

// recordAudit 写入一条卡密操作审计。
// 直接读 gin 上下文的 admin_id，不经过 ginutil.GetAdminID，
// 避免在响应已写出后再次写错误响应。审计失败不影响主流程。
func (h *AdminHandler) recordAudit(c *gin.Context, action, object string, detail jsonmap.JSON) {
	if h == nil || h.audit == nil || c == nil {
		return
	}
	raw, exists := c.Get("admin_id")
	if !exists {
		return
	}
	adminID, ok := raw.(uint)
	if !ok || adminID == 0 {
		return
	}
	if detail == nil {
		detail = jsonmap.JSON{}
	}
	if _, hasResult := detail["result"]; !hasResult {
		detail["result"] = "success"
	}
	_ = h.audit.Record(auditlogapp.AuthzRecord{
		OperatorAdminID:  adminID,
		OperatorUsername: strings.TrimSpace(c.GetString("username")),
		Action:           action,
		Role:             "card_secret",
		Object:           object,
		Method:           strings.ToUpper(c.Request.Method),
		RequestID:        strings.TrimSpace(c.GetString("request_id")),
		Detail:           detail,
	})
}

// CreateCardSecretBatchRequest 批量录入卡密请求
type CreateCardSecretBatchRequest struct {
	ProductID   uint     `json:"product_id" binding:"required"`
	SKUID       uint     `json:"sku_id"`
	Secrets     []string `json:"secrets" binding:"required"`
	BatchNo     string   `json:"batch_no"`
	Note        string   `json:"note"`
	Deduplicate *bool    `json:"deduplicate"`
}

// UpdateCardSecretRequest 更新卡密请求
type UpdateCardSecretRequest struct {
	Secret *string `json:"secret"`
	Status *string `json:"status"`
}

// CardSecretQueryRequest 卡密查询条件
type CardSecretQueryRequest struct {
	ProductID uint   `json:"product_id"`
	SKUID     uint   `json:"sku_id"`
	BatchID   uint   `json:"batch_id"`
	Status    string `json:"status"`
	Secret    string `json:"secret"`
	BatchNo   string `json:"batch_no"`
}

// BatchUpdateCardSecretStatusRequest 批量更新卡密状态请求
type BatchUpdateCardSecretStatusRequest struct {
	IDs     []uint                  `json:"ids"`
	BatchID uint                    `json:"batch_id"`
	Filter  *CardSecretQueryRequest `json:"filter"`
	Status  string                  `json:"status" binding:"required"`
}

// BatchDeleteCardSecretRequest 批量删除卡密请求
type BatchDeleteCardSecretRequest struct {
	IDs     []uint                  `json:"ids"`
	BatchID uint                    `json:"batch_id"`
	Filter  *CardSecretQueryRequest `json:"filter"`
}

// ExportCardSecretRequest 批量导出卡密请求
type ExportCardSecretRequest struct {
	IDs     []uint                  `json:"ids"`
	BatchID uint                    `json:"batch_id"`
	Filter  *CardSecretQueryRequest `json:"filter"`
	Format  string                  `json:"format" binding:"required"`
}

// ExportAvailableCardSecretRequest 可用卡密出库导出请求
type ExportAvailableCardSecretRequest struct {
	ProductID         uint   `json:"product_id" binding:"required"`
	SKUID             uint   `json:"sku_id"`
	BatchID           uint   `json:"batch_id"`
	Limit             int    `json:"limit" binding:"required"`
	Format            string `json:"format" binding:"required"`
	DeleteAfterExport bool   `json:"delete_after_export"`
}

func buildCardSecretListInput(filter *CardSecretQueryRequest) cardsecretapp.ListCardSecretInput {
	if filter == nil {
		return cardsecretapp.ListCardSecretInput{}
	}
	return cardsecretapp.ListCardSecretInput{
		ProductID: filter.ProductID,
		SKUID:     filter.SKUID,
		BatchID:   filter.BatchID,
		Status:    strings.TrimSpace(filter.Status),
		Secret:    strings.TrimSpace(filter.Secret),
		BatchNo:   strings.TrimSpace(filter.BatchNo),
	}
}

// CreateCardSecretBatch 批量录入卡密
func (h *AdminHandler) CreateCardSecretBatch(c *gin.Context) {
	adminID, ok := ginutil.GetAdminID(c)
	if !ok {
		return
	}
	var req CreateCardSecretBatchRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		ginutil.RespondBindError(c, err)
		return
	}

	batch, created, err := h.service.CreateCardSecretBatch(cardsecretapp.CreateCardSecretBatchInput{
		ProductID:   req.ProductID,
		SKUID:       req.SKUID,
		Secrets:     req.Secrets,
		BatchNo:     req.BatchNo,
		Note:        req.Note,
		Source:      constants.CardSecretSourceManual,
		AdminID:     adminID,
		Deduplicate: req.Deduplicate,
	})
	if err != nil {
		switch {
		case errors.Is(err, cardsecretapp.ErrProductSKURequired):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrProductSKUInvalid):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrInvalid):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrProductNotFound):
			ginutil.RespondError(c, response.CodeNotFound, "error.product_not_found", nil)
		case errors.Is(err, cardsecretapp.ErrProductFetchFailed):
			ginutil.RespondError(c, response.CodeInternal, "error.product_fetch_failed", err)
		case errors.Is(err, cardsecretapp.ErrBatchCreateFailed):
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_batch_create_failed", err)
		default:
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_create_failed", err)
		}
		return
	}

	response.Success(c, gin.H{
		"created":  created,
		"batch_id": batch.ID,
		"batch_no": batch.BatchNo,
	})
}

// ImportCardSecretCSV 导入 CSV 卡密
func (h *AdminHandler) ImportCardSecretCSV(c *gin.Context) {
	adminID, ok := ginutil.GetAdminID(c)
	if !ok {
		return
	}
	productID, err := ginutil.ParseQueryUint(c.PostForm("product_id"), true)
	if err != nil {
		ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		return
	}
	skuID, err := ginutil.ParseQueryUint(c.DefaultPostForm("sku_id", "0"), false)
	if err != nil {
		ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		return
	}
	file, err := c.FormFile("file")
	if err != nil {
		ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		return
	}
	batchNo := strings.TrimSpace(c.PostForm("batch_no"))
	note := strings.TrimSpace(c.PostForm("note"))
	deduplicate, err := ginutil.ParseOptionalBoolValue(c.PostForm("deduplicate"))
	if err != nil {
		ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		return
	}

	batch, created, err := h.service.ImportCardSecretCSV(cardsecretapp.ImportCardSecretCSVInput{
		ProductID:   productID,
		SKUID:       skuID,
		File:        file,
		BatchNo:     batchNo,
		Note:        note,
		AdminID:     adminID,
		Deduplicate: deduplicate,
	})
	if err != nil {
		switch {
		case errors.Is(err, cardsecretapp.ErrProductSKURequired):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrProductSKUInvalid):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrInvalid):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrProductNotFound):
			ginutil.RespondError(c, response.CodeNotFound, "error.product_not_found", nil)
		case errors.Is(err, cardsecretapp.ErrProductFetchFailed):
			ginutil.RespondError(c, response.CodeInternal, "error.product_fetch_failed", err)
		case errors.Is(err, cardsecretapp.ErrBatchCreateFailed):
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_batch_create_failed", err)
		default:
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_import_failed", err)
		}
		return
	}

	response.Success(c, gin.H{
		"created":  created,
		"batch_id": batch.ID,
		"batch_no": batch.BatchNo,
	})
}

// GetCardSecrets 获取卡密列表
func (h *AdminHandler) GetCardSecrets(c *gin.Context) {
	var productID uint
	rawProductID := strings.TrimSpace(c.Query("product_id"))
	if rawProductID != "" {
		parsed, err := ginutil.ParseQueryUint(rawProductID, false)
		if err != nil {
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
			return
		}
		productID = parsed
	}
	var skuID uint
	rawSKUID := strings.TrimSpace(c.Query("sku_id"))
	if rawSKUID != "" {
		parsed, err := ginutil.ParseQueryUint(rawSKUID, false)
		if err != nil {
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
			return
		}
		skuID = parsed
	}
	var batchID uint
	rawBatchID := strings.TrimSpace(c.Query("batch_id"))
	if rawBatchID != "" {
		parsed, err := ginutil.ParseQueryUint(rawBatchID, false)
		if err != nil {
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
			return
		}
		batchID = parsed
	}
	page, pageSize := ginutil.ParsePagination(c)
	status := strings.TrimSpace(c.Query("status"))
	secret := strings.TrimSpace(c.Query("secret"))
	batchNo := strings.TrimSpace(c.Query("batch_no"))

	items, total, err := h.service.ListCardSecrets(cardsecretapp.ListCardSecretInput{
		ProductID: productID,
		SKUID:     skuID,
		BatchID:   batchID,
		Status:    status,
		Secret:    secret,
		BatchNo:   batchNo,
		Page:      page,
		PageSize:  pageSize,
	})
	if err != nil {
		switch {
		case errors.Is(err, cardsecretapp.ErrProductSKURequired):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrProductSKUInvalid):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrInvalid):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		default:
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_fetch_failed", err)
		}
		return
	}

	pagination := response.BuildPagination(page, pageSize, total)
	response.SuccessWithPage(c, items, pagination)
}

// UpdateCardSecret 更新卡密
func (h *AdminHandler) UpdateCardSecret(c *gin.Context) {
	rawID, err := ginutil.ParseParamUint(c, "id")
	if err != nil {
		ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		return
	}

	var req UpdateCardSecretRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		ginutil.RespondBindError(c, err)
		return
	}

	secret := ""
	if req.Secret != nil {
		secret = *req.Secret
	}
	status := ""
	if req.Status != nil {
		status = *req.Status
	}
	if strings.TrimSpace(secret) == "" && strings.TrimSpace(status) == "" {
		ginutil.RespondError(c, response.CodeBadRequest, "error.bad_request", nil)
		return
	}

	item, err := h.service.UpdateCardSecret(rawID, secret, status)
	if err != nil {
		switch {
		case errors.Is(err, cardsecretapp.ErrNotFound):
			ginutil.RespondError(c, response.CodeNotFound, "error.card_secret_not_found", nil)
		case errors.Is(err, cardsecretapp.ErrInvalid):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrUpdateFailed):
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_update_failed", err)
		default:
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_update_failed", err)
		}
		return
	}

	response.Success(c, item)
}

// BatchUpdateCardSecretStatus 批量更新卡密状态
func (h *AdminHandler) BatchUpdateCardSecretStatus(c *gin.Context) {
	var req BatchUpdateCardSecretStatusRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		ginutil.RespondBindError(c, err)
		return
	}

	rows, err := h.service.BatchUpdateCardSecretStatus(req.IDs, req.BatchID, buildCardSecretListInput(req.Filter), req.Status)
	if err != nil {
		switch {
		case errors.Is(err, cardsecretapp.ErrInvalid):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrNotFound):
			ginutil.RespondError(c, response.CodeNotFound, "error.card_secret_not_found", nil)
		case errors.Is(err, cardsecretapp.ErrUpdateFailed):
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_update_failed", err)
		default:
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_update_failed", err)
		}
		return
	}

	response.Success(c, gin.H{
		"affected": rows,
	})
}

// BatchDeleteCardSecrets 批量删除卡密
func (h *AdminHandler) BatchDeleteCardSecrets(c *gin.Context) {
	var req BatchDeleteCardSecretRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		ginutil.RespondBindError(c, err)
		return
	}

	rows, err := h.service.BatchDeleteCardSecrets(req.IDs, req.BatchID, buildCardSecretListInput(req.Filter))
	if err != nil {
		switch {
		case errors.Is(err, cardsecretapp.ErrInvalid):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrNotFound):
			ginutil.RespondError(c, response.CodeNotFound, "error.card_secret_not_found", nil)
		case errors.Is(err, cardsecretapp.ErrDeleteFailed):
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_delete_failed", err)
		default:
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_delete_failed", err)
		}
		return
	}

	response.Success(c, gin.H{
		"affected": rows,
	})
}

// ExportCardSecrets 批量导出卡密
func (h *AdminHandler) ExportCardSecrets(c *gin.Context) {
	var req ExportCardSecretRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		ginutil.RespondBindError(c, err)
		return
	}

	content, contentType, err := h.service.ExportCardSecrets(req.IDs, req.BatchID, buildCardSecretListInput(req.Filter), req.Format)
	if err != nil {
		switch {
		case errors.Is(err, cardsecretapp.ErrInvalid):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrNotFound):
			ginutil.RespondError(c, response.CodeNotFound, "error.card_secret_not_found", nil)
		default:
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_fetch_failed", err)
		}
		return
	}

	normalizedFormat := strings.ToLower(strings.TrimSpace(req.Format))
	h.recordAudit(c, "card_secret.export", "card_secrets/export", jsonmap.JSON{
		"format":       normalizedFormat,
		"count":        estimateCardSecretCount(content, normalizedFormat),
		"bytes":        len(content),
		"ids_count":    len(req.IDs),
		"batch_id":     req.BatchID,
		"filter":       cardSecretFilterDetail(req.Filter),
		"content_type": contentType,
	})
	filename := "card-secrets-" + time.Now().Format("20060102-150405") + "." + normalizedFormat
	c.Header("Content-Type", contentType)
	c.Header("Content-Disposition", "attachment; filename=\""+filename+"\"")
	c.Data(200, contentType, content)
}

// ExportAvailableCardSecrets 从可用库存中导出卡密并出库
func (h *AdminHandler) ExportAvailableCardSecrets(c *gin.Context) {
	var req ExportAvailableCardSecretRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		ginutil.RespondBindError(c, err)
		return
	}

	result, err := h.service.ExportAvailableCardSecrets(cardsecretapp.ExportAvailableCardSecretInput{
		ProductID:         req.ProductID,
		SKUID:             req.SKUID,
		BatchID:           req.BatchID,
		Limit:             req.Limit,
		Format:            req.Format,
		DeleteAfterExport: req.DeleteAfterExport,
	})
	if err != nil {
		switch {
		case errors.Is(err, cardsecretapp.ErrInvalid),
			errors.Is(err, cardsecretapp.ErrProductSKUInvalid):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrProductNotFound),
			errors.Is(err, cardsecretapp.ErrNotFound):
			ginutil.RespondError(c, response.CodeNotFound, "error.card_secret_not_found", nil)
		case errors.Is(err, cardsecretapp.ErrInsufficient):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_insufficient", nil)
		case errors.Is(err, cardsecretapp.ErrUpdateFailed):
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_update_failed", err)
		case errors.Is(err, cardsecretapp.ErrDeleteFailed):
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_delete_failed", err)
		default:
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_fetch_failed", err)
		}
		return
	}

	normalizedFormat := strings.ToLower(strings.TrimSpace(req.Format))
	h.recordAudit(c, "card_secret.export_available", "card_secrets/export-available", jsonmap.JSON{
		"format":              normalizedFormat,
		"count":               result.Count,
		"bytes":               len(result.Content),
		"product_id":          req.ProductID,
		"sku_id":              req.SKUID,
		"batch_id":            req.BatchID,
		"limit":               req.Limit,
		"delete_after_export": req.DeleteAfterExport,
	})
	filename := "card-secrets-available-" + time.Now().Format("20060102-150405") + "." + normalizedFormat
	c.Header("Content-Type", result.ContentType)
	c.Header("Content-Disposition", "attachment; filename=\""+filename+"\"")
	c.Header("X-Exported-Count", strconv.Itoa(result.Count))
	c.Data(200, result.ContentType, result.Content)
}

// GetCardSecretStats 获取库存统计
func (h *AdminHandler) GetCardSecretStats(c *gin.Context) {
	productID, err := ginutil.ParseQueryUint(c.Query("product_id"), true)
	if err != nil {
		ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		return
	}
	skuID, err := ginutil.ParseQueryUint(c.DefaultQuery("sku_id", "0"), false)
	if err != nil {
		ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		return
	}
	stats, err := h.service.GetStats(productID, skuID)
	if err != nil {
		switch {
		case errors.Is(err, cardsecretapp.ErrProductSKURequired):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrProductSKUInvalid):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrInvalid):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		default:
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_stats_failed", err)
		}
		return
	}
	response.Success(c, stats)
}

// GetCardSecretBatches 获取卡密批次列表
func (h *AdminHandler) GetCardSecretBatches(c *gin.Context) {
	productID, err := ginutil.ParseQueryUint(c.Query("product_id"), true)
	if err != nil {
		ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		return
	}
	page, pageSize := ginutil.ParsePagination(c)
	skuID, err := ginutil.ParseQueryUint(c.DefaultQuery("sku_id", "0"), false)
	if err != nil {
		ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		return
	}

	items, total, err := h.service.ListBatches(productID, skuID, page, pageSize)
	if err != nil {
		switch {
		case errors.Is(err, cardsecretapp.ErrProductSKURequired):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrProductSKUInvalid):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		case errors.Is(err, cardsecretapp.ErrInvalid):
			ginutil.RespondError(c, response.CodeBadRequest, "error.card_secret_invalid", nil)
		default:
			ginutil.RespondError(c, response.CodeInternal, "error.card_secret_batch_fetch_failed", err)
		}
		return
	}
	pagination := response.BuildPagination(page, pageSize, total)
	response.SuccessWithPage(c, items, pagination)
}

// GetCardSecretTemplate 下载导入模板
func (h *AdminHandler) GetCardSecretTemplate(c *gin.Context) {
	content := "secret\nCARD-AAA-0001\nCARD-BBB-0002\n"
	c.Header("Content-Type", "text/csv; charset=utf-8")
	c.Header("Content-Disposition", "attachment; filename=\"card-secrets-template.csv\"")
	c.String(200, content)
}

// estimateCardSecretCount 估算导出的卡密条数。
// 末行可能没有换行符，需要单独补一行；csv 再减去表头。
func estimateCardSecretCount(content []byte, format string) int {
	if len(content) == 0 {
		return 0
	}
	lines := bytes.Count(content, []byte("\n"))
	if content[len(content)-1] != '\n' {
		lines++
	}
	if format == "csv" {
		lines--
	}
	if lines < 0 {
		return 0
	}
	return lines
}

// cardSecretFilterDetail 把筛选条件转成审计明细；只记录是否用了卡密关键字，不落具体串。
func cardSecretFilterDetail(filter *CardSecretQueryRequest) jsonmap.JSON {
	if filter == nil {
		return jsonmap.JSON{}
	}
	return jsonmap.JSON{
		"product_id":   filter.ProductID,
		"sku_id":       filter.SKUID,
		"batch_id":     filter.BatchID,
		"status":       filter.Status,
		"batch_no":     filter.BatchNo,
		"secret_query": filter.Secret != "",
	}
}
