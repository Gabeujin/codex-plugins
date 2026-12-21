using System;
using System.IO;
using System.Text;
using System.Runtime.InteropServices;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using System.Windows.Interop;
using System.Windows.Threading;

class Cue {
    [DllImport("user32")] static extern bool SetProcessDpiAwarenessContext(IntPtr ctx);
    [DllImport("user32")] static extern IntPtr SetThreadDpiAwarenessContext(IntPtr ctx);
    [DllImport("user32")] static extern int GetWindowLong(IntPtr h,int index);
    [DllImport("user32")] static extern int SetWindowLong(IntPtr h,int index,int value);
    [DllImport("user32")] static extern bool SetWindowDisplayAffinity(IntPtr h,int mode);
    [DllImport("user32")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32")] static extern IntPtr WindowFromPoint(PT p);
    [DllImport("user32")] static extern IntPtr MonitorFromPoint(PT p,int flags);
    [DllImport("user32")] static extern bool GetMonitorInfo(IntPtr h,ref Monitor m);
    [DllImport("user32")] static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int w,int height,int flags);
    [DllImport("user32")] static extern bool GetWindowRect(IntPtr h,out Box rect);
    [DllImport("user32")] static extern uint GetDpiForWindow(IntPtr h);
    struct PT { public int x,y; }
    struct Box { public int l,t,r,b; }
    struct Monitor { public int size; public Box bounds,work; public int flags; }
    public string action {get;set;}
    public string text {get;set;}
    public int? x {get;set;}
    public int? y {get;set;}
    public int width {get;set;}
    public int height {get;set;}
    public int radius {get;set;}
    public int duration {get;set;}
    PT point;
    Box screen;
    Window win;
    Canvas canvas;
    IntPtr handle,focus,under;
    double scale,cx,cy;
    bool excluded;
    const int Styles=0x08080020;
    static int Clamp(int n,int min,int max) {return Math.Max(min,Math.Min(n,max));}

    void Validate() {
        if(action!="guide" && action!="pulse_circle" && action!="tooltip" && action!="shape" && action!="arrow")
            throw new ArgumentException("Unknown action");
        if(duration==0) duration=3200;
        if(radius==0) radius=22;
        if(duration<400 || duration>15000 || radius<6 || radius>80) throw new ArgumentException("Timing or radius");
        if(width<0 || height<0 || width>16384 || height>16384 || (width==0)!=(height==0)) throw new ArgumentException("Box");
        if(action=="shape" && width==0) throw new ArgumentException("Missing box");
        if((action=="guide" || action=="tooltip") && (String.IsNullOrWhiteSpace(text) || text.Length>64 || text.Contains("\n") || text.Contains("\r")))
            throw new ArgumentException("Supply one short sentence");
        point=new PT{x=x.Value,y=y.Value};
        Monitor m=new Monitor{size=Marshal.SizeOf(typeof(Monitor))};
        if(!GetMonitorInfo(MonitorFromPoint(point,0),ref m)) throw new ArgumentException("No display at target");
        screen=m.bounds;
        if(width>screen.r-screen.l || height>screen.b-screen.t) throw new ArgumentException("Target exceeds monitor");
    }

    void Create() {
        focus=GetForegroundWindow();
        under=WindowFromPoint(point);
        canvas=new Canvas{IsHitTestVisible=false};
        win=new Window{WindowStyle=WindowStyle.None,AllowsTransparency=true,Background=Brushes.Transparent,
            ShowActivated=false,ShowInTaskbar=false,Topmost=true,Focusable=false,ResizeMode=ResizeMode.NoResize,
            Width=1,Height=1,Content=canvas};
        handle=new WindowInteropHelper(win).EnsureHandle();
        SetWindowLong(handle,-20,GetWindowLong(handle,-20)|Styles);
        if((GetWindowLong(handle,-20)&Styles)!=Styles) throw new Exception("Input transparency unavailable");
        excluded=SetWindowDisplayAffinity(handle,0x11);
        Position(point.x,point.y,1,1);
        scale=GetDpiForWindow(handle)/96.0;
    }

    void Position(int left,int top,int w,int h) {
        if(!SetWindowPos(handle,new IntPtr(-1),left,top,w,h,16)) throw new Exception("Position failed");
    }

    void Layout() {
        int w=Math.Min(screen.r-screen.l,width+(int)(760*scale));
        int h=Math.Min(screen.b-screen.t,height+(int)(480*scale));
        int left=Clamp(point.x-w/2,screen.l,screen.r-w);
        int top=Clamp(point.y-h/2,screen.t,screen.b-h);
        Position(left,top,w,h);
        win.Show();
        Position(left,top,w,h);
        win.UpdateLayout();
        scale=PresentationSource.FromVisual(canvas).CompositionTarget.TransformToDevice.M11;
        cx=(point.x-left)/scale;
        cy=(point.y-top)/scale;
        canvas.Width=w/scale;
        canvas.Height=h/scale;
    }

    void Add(UIElement item,double left,double top) {
        Canvas.SetLeft(item,left);
        Canvas.SetTop(item,top);
        canvas.Children.Add(item);
    }

    void Outline(Shape item,int layer,double left,double top) {
        item.Stroke=layer==0 ? Brushes.Black : Brushes.White;
        item.StrokeThickness=layer==0 ? 5 : 2;
        item.StrokeLineJoin=PenLineJoin.Round;
        item.StrokeStartLineCap=item.StrokeEndLineCap=PenLineCap.Round;
        Add(item,left,top);
    }

    void Ring(int layer) {
        double r=radius;
        var circle=new Ellipse{Width=2*r,Height=2*r,RenderTransformOrigin=new Point(.5,.5)};
        Outline(circle,layer,cx-r,cy-r);
        if(!SystemParameters.ClientAreaAnimation) return;
        var transform=new ScaleTransform();
        circle.RenderTransform=transform;
        var pulse=new DoubleAnimation(.74,1.08,TimeSpan.FromMilliseconds(550)){
            AutoReverse=true,RepeatBehavior=RepeatBehavior.Forever, EasingFunction=new SineEase()};
        transform.BeginAnimation(ScaleTransform.ScaleXProperty,pulse);
        transform.BeginAnimation(ScaleTransform.ScaleYProperty,pulse);
    }

    void Arrow(int layer,double edge,bool down) {
        double sign=down ? 1 : -1;
        double tip=edge+10*sign;
        var points=new PointCollection{new Point(cx,tip+29*sign),new Point(cx,tip),
            new Point(cx-7,tip+8*sign),new Point(cx,tip),new Point(cx+7,tip+8*sign)};
        Outline(new Polyline{Points=points},layer,0,0);
    }

    void Label(double edge,bool down) {
        var label=new TextBlock{Text=text,FontFamily=new FontFamily("Malgun Gothic"),FontSize=16,
            Foreground=Brushes.White,FontWeight=FontWeights.SemiBold,TextWrapping=TextWrapping.Wrap,MaxWidth=300};
        var card=new Border{Child=label,Background=new SolidColorBrush(Color.FromRgb(18,18,20)),
            BorderBrush=Brushes.White,BorderThickness=new Thickness(1.5),Padding=new Thickness(16,10,16,11),
            CornerRadius=new CornerRadius(12)};
        card.Measure(new Size(Double.PositiveInfinity,Double.PositiveInfinity));
        double w=card.DesiredSize.Width,h=card.DesiredSize.Height;
        double left=Math.Max(5,Math.Min(cx-w/2,canvas.Width-w-5));
        double top=down ? edge+48 : edge-48-h;
        if(top<0 || top+h>canvas.Height) top=down ? 2*cy-edge-48-h : 2*cy-edge+48;
        if(top<0 || top+h>canvas.Height) top=cy<canvas.Height/2 ? canvas.Height-h-5 : 5;
        if(top<0 || top+h>canvas.Height || left+w>canvas.Width) throw new Exception("No room for label");
        Add(card,left,top);
    }

    void Draw() {
        double w=width/scale+12,h=height/scale+12;
        bool down=cy<canvas.Height/2;
        double gap=Math.Max(height==0 ? 0 : h/2,radius*1.1);
        double edge=cy+(down ? gap : -gap);
        for(int i=0;i<2;i++) {
            if(action=="pulse_circle" || action=="guide") Ring(i);
            if(action=="shape" || (action=="guide" && width>0))
                Outline(new Rectangle{Width=w,Height=h,RadiusX=9,RadiusY=9},i,cx-w/2,cy-h/2);
            if(action=="arrow" || action=="guide") Arrow(i,edge,down);
        }
        if(action=="guide" || action=="tooltip") Label(edge,down);
        win.UpdateLayout();
    }

    void Preview(string file) {
        var bmp=new RenderTargetBitmap((int)canvas.Width,(int)canvas.Height,96,96,PixelFormats.Pbgra32);
        bmp.Render(canvas);
        var png=new PngBitmapEncoder();
        png.Frames.Add(BitmapFrame.Create(bmp));
        using(var output=File.Open(file,FileMode.CreateNew)) png.Save(output);
    }

    void Verify() {
        Box rect;
        if(!GetWindowRect(handle,out rect) || Math.Abs(rect.l+cx*scale-point.x)>1 || Math.Abs(rect.t+cy*scale-point.y)>1)
            throw new Exception("Misaligned");
        if((GetWindowLong(handle,-20)&(Styles|8))!=(Styles|8) || WindowFromPoint(point)==handle)
            throw new Exception("Window style or hit test");
        foreach(UIElement item in canvas.Children) {
            var card=item as Border;
            if(card!=null && WindowFromPoint(new PT{x=rect.l+(int)((Canvas.GetLeft(card)+15)*scale),
                y=rect.t+(int)((Canvas.GetTop(card)+15)*scale)})==handle) throw new Exception("Label intercepts input");
        }
        Console.WriteLine("scale={0} excluded={1} focusStable={2} targetStable={3} layers={4}",
            scale,excluded,focus==GetForegroundWindow(),under==WindowFromPoint(point),canvas.Children.Count);
    }

    static DoubleAnimation Ease(double from,double to,int delay,int ms) {
        return new DoubleAnimation(from,to,TimeSpan.FromMilliseconds(ms)){
            BeginTime=TimeSpan.FromMilliseconds(delay),
            EasingFunction=new CubicEase{EasingMode=EasingMode.EaseOut}};
    }

    void Reveal(UIElement item) {
        bool label=item is Border, arrow=item is Polyline;
        int delay=Math.Min(label?110:arrow?65:0,duration/8);
        int ms=Math.Min(320,duration/3);
        item.Opacity=0;
        item.BeginAnimation(UIElement.OpacityProperty,Ease(0,1,delay,ms));
        if(item is Ellipse) return;
        var shift=new TranslateTransform();
        var zoom=new ScaleTransform();
        var group=new TransformGroup();
        group.Children.Add(zoom);
        group.Children.Add(shift);
        item.RenderTransformOrigin=new Point(.5,.5);
        item.RenderTransform=group;
        if(label||arrow) shift.BeginAnimation(TranslateTransform.YProperty,Ease(cy<canvas.Height/2?12:-12,0,delay,ms));
        zoom.BeginAnimation(ScaleTransform.ScaleXProperty,Ease(label ? .94 : .98,1,delay,ms));
        zoom.BeginAnimation(ScaleTransform.ScaleYProperty,Ease(.94,1,delay,ms));
    }

    bool fading;
    void Fade() {
        if(fading) return;
        fading=true;
        var fade=Ease(1,0,0,SystemParameters.ClientAreaAnimation?Math.Min(240,duration/4):1);
        fade.Completed+=delegate {win.Close();Dispatcher.ExitAllFrames();};
        canvas.BeginAnimation(UIElement.OpacityProperty,fade);
    }

    void StartMotion(string[] args) {
        if(SystemParameters.ClientAreaAnimation)
            foreach(UIElement item in canvas.Children) Reveal(item);
        var timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(duration-(SystemParameters.ClientAreaAnimation?Math.Min(240,duration/4):1))};
        timer.Tick+=delegate {timer.Stop();Fade();};
        timer.Start();
        if(Array.IndexOf(args,"--controlled")>=0)
            System.Threading.ThreadPool.QueueUserWorkItem(delegate {
                Console.ReadLine();
                win.Dispatcher.BeginInvoke(new Action(Fade));
            });
    }

    void Display(string[] args) {
        Create();
        Layout();
        Draw();
        Verify();
        if(args.Length==2 && args[0]=="--preview") Preview(args[1]);
        StartMotion(args);
        if(args.Length==1 && args[0]=="--motion") {
            var clock=System.Diagnostics.Stopwatch.StartNew();
            int next=0;
            CompositionTarget.Rendering+=delegate {
                if(clock.ElapsedMilliseconds>=next && next<duration) {
                    Console.WriteLine("{0} {1:F3} {2:F3}",clock.ElapsedMilliseconds,canvas.Opacity,canvas.Children[canvas.Children.Count-1].Opacity);
                    next+=65;
                }
            };
        }
        Dispatcher.Run();
    }

    [STAThread] static int Main(string[] args) {
        try {
            var dpi=new IntPtr(-4);
            if(!SetProcessDpiAwarenessContext(dpi) && SetThreadDpiAwarenessContext(dpi)==IntPtr.Zero)
                throw new Exception("DPI context");
            Console.InputEncoding=new UTF8Encoding(false,true);
            var cue=new JavaScriptSerializer{MaxJsonLength=2048}.Deserialize<Cue>(Console.ReadLine());
            cue.Validate();
            cue.Display(args);
            return 0;
        } catch(Exception e) {
            Console.Error.WriteLine("Cue failed: "+e.GetType().Name+" "+e.Message);
            return 1;
        }
    }
}
