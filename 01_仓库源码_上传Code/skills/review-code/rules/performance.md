# 性能专科

检查异步函数里的 time.sleep、没有显式 timeout 的 requests 调用、循环内逐项 execute/query。循环查询只是待核对的 N+1 信号，不声称已测得性能退化。
