# Used only by browser-facing virtual hosts, in addition to the explicit LAN listener.
listen 0.0.0.0:443 ssl;
if ($ssl_server_name != $host) { return 421; }
set $cube_extra_path "";
if ($server_addr != $cube_lan_address) { set $cube_extra_path $uri; }
if ($cube_extra_path ~* "^/(join|cube-module|internal|cube-node|cube-toolkit|edge-end)(/|$)") { return 404; }
