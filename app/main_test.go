package main

import (
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestRoutes(t *testing.T) {
	h := handler()
	for path, want := range map[string]int{
		"/":        http.StatusOK,
		"/healthz": http.StatusNoContent,
		"/fail":    http.StatusInternalServerError,
		"/nope":    http.StatusNotFound,
	} {
		rec := httptest.NewRecorder()
		h.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, path, nil))
		if rec.Code != want {
			t.Errorf("GET %s = %d, want %d", path, rec.Code, want)
		}
	}
}
