import sys

if sys.argv[1:2] == ["hook"]:  # skips loading the server, which would slow down every prompt
    from .hook import main
    main(*sys.argv[3:4])
else:
    from .server import main
    main()
