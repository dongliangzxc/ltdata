"""Read-only emergency fallback: keep p92 and all month versions, stop worker."""
def install_readonly(app):
    from starlette.responses import JSONResponse
    @app.middleware('http')
    async def readonly(request,call_next):
        if request.method not in {'GET','HEAD','OPTIONS'} and request.url.path!='/api/auth/login':
            return JSONResponse({'detail':'发布校验未完成，系统暂为只读，请稍后重试'},status_code=503)
        return await call_next(request)
if __name__=='__main__':
    from app.main import app
    import uvicorn
    install_readonly(app)
    uvicorn.run(app,host='0.0.0.0',port=8000)
