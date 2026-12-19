using System;
using System.Collections.Generic;

namespace MDPro3
{
    static class Program
    {
        public const string PATH_EXPANSIONS = "Expansions";
    }

    static class ZipHelper
    {
        public static List<string> GetAllCdbTempPath() => new();
    }
}

namespace MDPro3.Utility
{
    static class Language
    {
        public static string GetConfig() => "zh-CN";
    }
}

namespace YGOSharp.OCGWrapper
{
    static class CardsManager
    {
        public static Card GetCard(int id) => NamedCardsManager.GetCard(id);
    }
}
