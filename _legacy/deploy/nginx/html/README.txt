kege-portal\deploy\nginx\html\portal-compat.js

将本注释替换为：
<script src="/portal-compat.js" defer></script>

然后把这段 <script> 粘贴到 原始总看板 HTML 的 </body> 之前。

注意：portal-compat.js 已部署在 nginx 容器中，访问
http://localhost/portal.html 即可被同源加载。
