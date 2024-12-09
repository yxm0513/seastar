define({
  api: [
    {
      type: "POST",
      url: "/rtsps",
      title: "批量删除",
      version: "0.0.1",
      name: "delete_rtsps",
      group: "rtsp",
      success: {
        fields: {
          "Success 200": [
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "status",
              description: "<p>状态</p>",
            },
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "success",
              description: "<p>rtsp记录</p>",
            },
          ],
        },
        examples: [
          {
            title: "成功返回:",
            content:
              'HTTP 1.1/ 200K\n{\n    "status": "ok",\n    \'success\': [],\n}',
            type: "Json",
          },
        ],
      },
      filename: "vms/views.py",
      groupTitle: "rtsp",
      sampleRequest: [
        {
          url: "http://10.151.3.74:3700/rtsps",
        },
      ],
    },
    {
      type: "GET",
      url: "/rtsps",
      title: "获取所有rtsp记录",
      version: "0.0.1",
      name: "get_rtsps",
      group: "rtsp",
      parameter: {
        fields: {
          Parameter: [
            {
              group: "Parameter",
              type: "String",
              optional: false,
              field: "query",
              defaultValue: "deleted",
              description: "<p>查询已经被删除的记录</p>",
            },
          ],
        },
      },
      success: {
        fields: {
          "Success 200": [
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "status",
              description: "<p>状态</p>",
            },
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "data",
              description: "<p>rtsp记录</p>",
            },
          ],
        },
        examples: [
          {
            title: "成功返回:",
            content:
              'HTTP 1.1/ 200K\n{"status": "ok",\n\'data\': [\n    {\n        id: int\n        md5: str\n        rtsp: str\n        file: str\n        path: str\n        ff_conf: str\n        thumbnail: str\n        tags: str\n        info: str\n        status: int\n        comments: str\n        scan_id: str\n        date_added: str\n    },\n    ...\n]\n}',
            type: "Json",
          },
        ],
      },
      filename: "vms/views.py",
      groupTitle: "rtsp",
      sampleRequest: [
        {
          url: "http://10.151.3.74:3700/rtsps",
        },
      ],
    },
    {
      type: "DELETE",
      url: "/rtsp/<int:rtsp_id>",
      title: "删除rtsp记录",
      version: "0.0.1",
      name: "rtsp_delete",
      group: "rtsp",
      success: {
        fields: {
          "Success 200": [
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "status",
              description: "<p>状态</p>",
            },
          ],
        },
        examples: [
          {
            title: "成功返回:",
            content: 'HTTP 1.1/ 200K\n{\n    "status": "ok"\n}',
            type: "Json",
          },
        ],
      },
      filename: "vms/views.py",
      groupTitle: "rtsp",
      sampleRequest: [
        {
          url: "http://10.151.3.74:3700/rtsp/<int:rtsp_id>",
        },
      ],
    },
    {
      type: "GET",
      url: "/rtsp/<int:rtsp_id>",
      title: "获取rtsp记录详情",
      version: "0.0.1",
      name: "rtsp_get",
      group: "rtsp",
      success: {
        fields: {
          "Success 200": [
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "status",
              description: "<p>状态</p>",
            },
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "data",
              description: "<p>rtsp记录</p>",
            },
          ],
        },
        examples: [
          {
            title: "成功返回:",
            content:
              'HTTP 1.1/ 200K\n{"status": "ok",\n\'data\':\n    {\n        id: int\n        md5: str\n        rtsp: str\n        file: str\n        path: str\n        ff_conf: str\n        thumbnail: str\n        tags: str\n        info: str\n        status: int\n        comments: str\n        scan_id: str\n        date_added: str\n    },\n}',
            type: "Json",
          },
        ],
      },
      filename: "vms/views.py",
      groupTitle: "rtsp",
      sampleRequest: [
        {
          url: "http://10.151.3.74:3700/rtsp/<int:rtsp_id>",
        },
      ],
    },
    {
      type: "PUT",
      url: "/rtsp/<int:rtsp_id>",
      title: "更新rtsp记录",
      version: "0.0.1",
      name: "rtsp_update",
      group: "rtsp",
      success: {
        fields: {
          "Success 200": [
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "status",
              description: "<p>状态</p>",
            },
          ],
        },
        examples: [
          {
            title: "成功返回:",
            content: 'HTTP 1.1/ 200K\n{\n    "status": "ok"\n}',
            type: "Json",
          },
        ],
      },
      filename: "vms/views.py",
      groupTitle: "rtsp",
      sampleRequest: [
        {
          url: "http://10.151.3.74:3700/rtsp/<int:rtsp_id>",
        },
      ],
    },
    {
      type: "GET",
      url: "/tag/<string:tag>",
      title: "获取tag 相关的rtsp记录",
      version: "0.0.1",
      name: "tag",
      group: "rtsp",
      success: {
        fields: {
          "Success 200": [
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "status",
              description: "<p>状态</p>",
            },
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "data",
              description: "<p>rtsp记录</p>",
            },
          ],
        },
        examples: [
          {
            title: "成功返回:",
            content:
              'HTTP 1.1/ 200K\n{"status": "ok",\n\'data\': [\n     rtsp记录\n    ...\n]\n}',
            type: "Json",
          },
        ],
      },
      filename: "vms/views.py",
      groupTitle: "rtsp",
      sampleRequest: [
        {
          url: "http://10.151.3.74:3700/tag/<string:tag>",
        },
      ],
    },
    {
      type: "GET",
      url: "/search",
      title: "搜索相关的rtsp记录",
      version: "0.0.1",
      name: "tag",
      group: "rtsp",
      parameter: {
        fields: {
          Parameter: [
            {
              group: "Parameter",
              type: "String",
              optional: false,
              field: "q",
              description: "<p>关键字</p>",
            },
          ],
        },
      },
      success: {
        fields: {
          "Success 200": [
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "status",
              description: "<p>状态</p>",
            },
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "data",
              description: "<p>rtsp记录</p>",
            },
          ],
        },
        examples: [
          {
            title: "成功返回:",
            content:
              'HTTP 1.1/ 200K\n{"status": "ok",\n\'data\': [\n     rtsp记录\n    ...\n]\n}',
            type: "Json",
          },
        ],
      },
      filename: "vms/views.py",
      groupTitle: "rtsp",
      sampleRequest: [
        {
          url: "http://10.151.3.74:3700/search",
        },
      ],
    },
    {
      type: "GET",
      url: "/tags",
      title: "获取所有tags",
      version: "0.0.1",
      name: "tags",
      group: "rtsp",
      success: {
        fields: {
          "Success 200": [
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "status",
              description: "<p>状态</p>",
            },
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "data",
              description: "<p>tags记录</p>",
            },
          ],
        },
        examples: [
          {
            title: "成功返回:",
            content:
              "HTTP 1.1/ 200K\n{\"status\": \"ok\",\n'data': [\n    {\n        'tags' :  str\n        'count' : int\n        'obj' :  rtsp记录\n    },\n    ...\n]\n}",
            type: "Json",
          },
        ],
      },
      filename: "vms/views.py",
      groupTitle: "rtsp",
      sampleRequest: [
        {
          url: "http://10.151.3.74:3700/tags",
        },
      ],
    },
    {
      type: "PUT",
      url: "/rtsps",
      title: "批量更新",
      version: "0.0.1",
      name: "update_rtsps",
      group: "rtsp",
      success: {
        fields: {
          "Success 200": [
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "status",
              description: "<p>状态</p>",
            },
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "success",
              description: "<p>rtsp记录</p>",
            },
          ],
        },
        examples: [
          {
            title: "成功返回:",
            content:
              'HTTP 1.1/ 200K\n{\n    "status": "ok",\n    \'success\': [],\n}',
            type: "Json",
          },
        ],
      },
      filename: "vms/views.py",
      groupTitle: "rtsp",
      sampleRequest: [
        {
          url: "http://10.151.3.74:3700/rtsps",
        },
      ],
    },
    {
      type: "GET",
      url: "/action",
      title: "扫描相关操作",
      version: "0.0.1",
      name: "action",
      group: "scans",
      parameter: {
        fields: {
          RequestBody: [
            {
              group: "RequestBody",
              type: "String",
              optional: false,
              field: "event_id",
              description:
                "<p>1： 启动扫描， 2： 获取扫描状态， 3. 停止扫描，</p>",
            },
          ],
        },
      },
      success: {
        fields: {
          "Success 200": [
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "status",
              description: "<p>状态</p>",
            },
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "data",
              description: "<p>扫描记录</p>",
            },
          ],
        },
        examples: [
          {
            title: "成功返回:",
            content: 'HTTP 1.1/ 200K\n{\n    "status": "ok",\n    ]\n}',
            type: "Json",
          },
        ],
      },
      error: {
        examples: [
          {
            title: "Error-Response:",
            content:
              '{\n     "status": "false",\n     "msg": "有扫描进行中 ... "\n }',
            type: "json",
          },
        ],
      },
      filename: "vms/views.py",
      groupTitle: "scans",
      sampleRequest: [
        {
          url: "http://10.151.3.74:3700/action",
        },
      ],
    },
    {
      type: "GET",
      url: "/scan/<int:scan_id>",
      title: "获取单次扫描信息",
      version: "0.0.1",
      name: "scan",
      group: "scans",
      success: {
        fields: {
          "Success 200": [
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "status",
              description: "<p>状态</p>",
            },
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "data",
              description: "<p>扫描记录</p>",
            },
          ],
        },
        examples: [
          {
            title: "成功返回:",
            content:
              'HTTP 1.1/ 200K\n{\n    "status": "ok",\n    \'data\': {\n        id: int\n        percentage: int\n        status: int\n        log: str\n    }\n}',
            type: "Json",
          },
        ],
      },
      filename: "vms/views.py",
      groupTitle: "scans",
      sampleRequest: [
        {
          url: "http://10.151.3.74:3700/scan/<int:scan_id>",
        },
      ],
    },
    {
      type: "GET",
      url: "/scans",
      title: "获取所有扫描记录",
      version: "0.0.1",
      name: "scans",
      group: "scans",
      success: {
        fields: {
          "Success 200": [
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "status",
              description: "<p>状态</p>",
            },
            {
              group: "Success 200",
              type: "Object",
              optional: false,
              field: "data",
              description: "<p>扫描记录</p>",
            },
          ],
        },
        examples: [
          {
            title: "成功返回:",
            content:
              'HTTP 1.1/ 200K\n{\n    "status": "ok",\n    \'data\': [{\n        id: int\n        percentage: int\n        status: int\n        log: str\n    },\n    ....\n    ]\n}',
            type: "Json",
          },
        ],
      },
      filename: "vms/views.py",
      groupTitle: "scans",
      sampleRequest: [
        {
          url: "http://10.151.3.74:3700/scans",
        },
      ],
    },
  ],
});
