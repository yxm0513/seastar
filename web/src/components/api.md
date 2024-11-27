<a name="top"></a>
#  v0.0.1

视频管理系统接口文档

# Table of contents

- [rtsp](#rtsp)
  - [删除rtsp记录](#删除rtsp记录)
  - [批量删除](#批量删除)
  - [批量更新](#批量更新)
  - [搜索相关的rtsp记录](#搜索相关的rtsp记录)
  - [更新rtsp记录](#更新rtsp记录)
  - [获取rtsp记录详情](#获取rtsp记录详情)
  - [获取tag 相关的rtsp记录](#获取tag-相关的rtsp记录)
  - [获取所有rtsp记录](#获取所有rtsp记录)
  - [获取所有tags](#获取所有tags)
- [scans](#scans)
  - [扫描相关操作](#扫描相关操作)
  - [获取单次扫描信息](#获取单次扫描信息)
  - [获取所有扫描记录](#获取所有扫描记录)

___


# <a name='rtsp'></a> rtsp

## <a name='删除rtsp记录'></a> 删除rtsp记录
[Back to top](#top)

```
DELETE /rtsp/<int:rtsp_id>
```

### Success response

#### Success response - `Success 200`

| Name     | Type       | Description                           |
|----------|------------|---------------------------------------|
| status | `Object` | <p>状态</p> |

### Success response example

#### Success response example - `成功返回:`

```Json
HTTP 1.1/ 200K
{
    "status": "ok"
}
```

## <a name='批量删除'></a> 批量删除
[Back to top](#top)

```
POST /rtsps
```

### Success response

#### Success response - `Success 200`

| Name     | Type       | Description                           |
|----------|------------|---------------------------------------|
| status | `Object` | <p>状态</p> |
| success | `Object` | <p>rtsp记录</p> |

### Success response example

#### Success response example - `成功返回:`

```Json
HTTP 1.1/ 200K
{
    "status": "ok",
    'success': [],
}
```

## <a name='批量更新'></a> 批量更新
[Back to top](#top)

```
PUT /rtsps
```

### Success response

#### Success response - `Success 200`

| Name     | Type       | Description                           |
|----------|------------|---------------------------------------|
| status | `Object` | <p>状态</p> |
| success | `Object` | <p>rtsp记录</p> |

### Success response example

#### Success response example - `成功返回:`

```Json
HTTP 1.1/ 200K
{
    "status": "ok",
    'success': [],
}
```

## <a name='搜索相关的rtsp记录'></a> 搜索相关的rtsp记录
[Back to top](#top)

```
GET /search
```

### Parameters - `Parameter`

| Name     | Type       | Description                           |
|----------|------------|---------------------------------------|
| q | `String` | <p>关键字</p> |

### Success response

#### Success response - `Success 200`

| Name     | Type       | Description                           |
|----------|------------|---------------------------------------|
| status | `Object` | <p>状态</p> |
| data | `Object` | <p>rtsp记录</p> |

### Success response example

#### Success response example - `成功返回:`

```Json
HTTP 1.1/ 200K
{"status": "ok",
'data': [
     rtsp记录
    ...
]
}
```

## <a name='更新rtsp记录'></a> 更新rtsp记录
[Back to top](#top)

```
PUT /rtsp/<int:rtsp_id>
```

### Success response

#### Success response - `Success 200`

| Name     | Type       | Description                           |
|----------|------------|---------------------------------------|
| status | `Object` | <p>状态</p> |

### Success response example

#### Success response example - `成功返回:`

```Json
HTTP 1.1/ 200K
{
    "status": "ok"
}
```

## <a name='获取rtsp记录详情'></a> 获取rtsp记录详情
[Back to top](#top)

```
GET /rtsp/<int:rtsp_id>
```

### Success response

#### Success response - `Success 200`

| Name     | Type       | Description                           |
|----------|------------|---------------------------------------|
| status | `Object` | <p>状态</p> |
| data | `Object` | <p>rtsp记录</p> |

### Success response example

#### Success response example - `成功返回:`

```Json
HTTP 1.1/ 200K
{"status": "ok",
'data':
    {
        id: int
        md5: str
        rtsp: str
        file: str
        path: str
        ff_conf: str
        thumbnail: str
        tags: str
        info: str
        status: int
        comments: str
        scan_id: str
        date_added: str
    },
}
```

## <a name='获取tag-相关的rtsp记录'></a> 获取tag 相关的rtsp记录
[Back to top](#top)

```
GET /tag/<string:tag>
```

### Success response

#### Success response - `Success 200`

| Name     | Type       | Description                           |
|----------|------------|---------------------------------------|
| status | `Object` | <p>状态</p> |
| data | `Object` | <p>rtsp记录</p> |

### Success response example

#### Success response example - `成功返回:`

```Json
HTTP 1.1/ 200K
{"status": "ok",
'data': [
     rtsp记录
    ...
]
}
```

## <a name='获取所有rtsp记录'></a> 获取所有rtsp记录
[Back to top](#top)

```
GET /rtsps
```

### Parameters - `Parameter`

| Name     | Type       | Description                           |
|----------|------------|---------------------------------------|
| query | `String` | <p>查询已经被删除的记录</p>_Default value: deleted_<br> |

### Success response

#### Success response - `Success 200`

| Name     | Type       | Description                           |
|----------|------------|---------------------------------------|
| status | `Object` | <p>状态</p> |
| data | `Object` | <p>rtsp记录</p> |

### Success response example

#### Success response example - `成功返回:`

```Json
HTTP 1.1/ 200K
{"status": "ok",
'data': [
    {
        id: int
        md5: str
        rtsp: str
        file: str
        path: str
        ff_conf: str
        thumbnail: str
        tags: str
        info: str
        status: int
        comments: str
        scan_id: str
        date_added: str
    },
    ...
]
}
```

## <a name='获取所有tags'></a> 获取所有tags
[Back to top](#top)

```
GET /tags
```

### Success response

#### Success response - `Success 200`

| Name     | Type       | Description                           |
|----------|------------|---------------------------------------|
| status | `Object` | <p>状态</p> |
| data | `Object` | <p>tags记录</p> |

### Success response example

#### Success response example - `成功返回:`

```Json
HTTP 1.1/ 200K
{"status": "ok",
'data': [
    {
        'tags' :  str
        'count' : int
        'obj' :  rtsp记录
    },
    ...
]
}
```

# <a name='scans'></a> scans

## <a name='扫描相关操作'></a> 扫描相关操作
[Back to top](#top)

```
GET /action
```

### Parameters - `RequestBody`

| Name     | Type       | Description                           |
|----------|------------|---------------------------------------|
| event_id | `String` | <p>1： 启动扫描， 2： 获取扫描状态， 3. 停止扫描，</p> |

### Success response

#### Success response - `Success 200`

| Name     | Type       | Description                           |
|----------|------------|---------------------------------------|
| status | `Object` | <p>状态</p> |
| data | `Object` | <p>扫描记录</p> |

### Success response example

#### Success response example - `成功返回:`

```Json
HTTP 1.1/ 200K
{
    "status": "ok",
    ]
}
```

### Error response example

#### Error response example - `Error-Response:`

```json
{
     "status": "false",
     "msg": "有扫描进行中 ... "
 }
```

## <a name='获取单次扫描信息'></a> 获取单次扫描信息
[Back to top](#top)

```
GET /scan/<int:scan_id>
```

### Success response

#### Success response - `Success 200`

| Name     | Type       | Description                           |
|----------|------------|---------------------------------------|
| status | `Object` | <p>状态</p> |
| data | `Object` | <p>扫描记录</p> |

### Success response example

#### Success response example - `成功返回:`

```Json
HTTP 1.1/ 200K
{
    "status": "ok",
    'data': {
        id: int
        percentage: int
        status: int
        log: str
    }
}
```

## <a name='获取所有扫描记录'></a> 获取所有扫描记录
[Back to top](#top)

```
GET /scans
```

### Success response

#### Success response - `Success 200`

| Name     | Type       | Description                           |
|----------|------------|---------------------------------------|
| status | `Object` | <p>状态</p> |
| data | `Object` | <p>扫描记录</p> |

### Success response example

#### Success response example - `成功返回:`

```Json
HTTP 1.1/ 200K
{
    "status": "ok",
    'data': [{
        id: int
        percentage: int
        status: int
        log: str
    },
    ....
    ]
}
```

